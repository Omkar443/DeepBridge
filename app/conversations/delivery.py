"""Ordered, acknowledged context delivery within the original request deadline."""

import asyncio
from contextlib import aclosing
from time import perf_counter

from app.browser.states import SubmissionState
from app.conversations.hybrid import owned_chat_url
from app.conversations.transfer import TransferStore
from app.errors import GatewayError
from app.protocol.events import ReasoningDelta, RetryNotice


async def deliver(
    service, worker, source, request, request_id, timings, deadline, limits, verify=None
):
    if verify is not None:
        replacement = await verify()
        if replacement is not None:
            source = replacement
    scope = request._hybrid_session or request.conversation_id or request_id
    transfer = TransferStore(service.settings.context_transfer_dir).open(
        scope, source, worker.page.url, *limits
    )
    data = transfer.data
    timings["context_transfer_parts"] = data["total"]
    timings["context_transfer_source_chars"] = len(source)
    timings["context_transfer_resumed_parts"] = data["acknowledged"]
    url = data["url"]

    async def bind_first(number):
        nonlocal url
        if (
            number == 1
            and url == "https://chat.deepseek.com/"
            and owned_chat_url(worker.page.url)
            and await worker.adapter.transfer_receipt(transfer.message(1), transfer.ack(1))
        ):
            url = data["url"] = worker.page.url

    async def guarded():
        if worker.page.url != url:
            raise GatewayError(
                "context_transfer_changed",
                "The selected chat changed during context transfer. "
                "The saved source remains available.",
                409,
            )
        if data["acknowledged"]:
            number = data["acknowledged"]
            if not await worker.adapter.transfer_receipt(
                transfer.message(number), transfer.ack(number)
            ):
                raise GatewayError(
                    "context_transfer_changed",
                    "The last native transfer receipt changed. "
                    "No further part or activation was sent.",
                    409,
                )
        return None

    # A disconnect may arrive after a complete ACK but before its journal commit.
    # Only the exact native pair can promote this pending part; never blind resend.
    if data["pending"] is not None:
        number = data["pending"]
        if await worker.adapter.transfer_receipt(transfer.message(number), transfer.ack(number)):
            await bind_first(number)
            data.update(acknowledged=number, pending=None, state="staging", signature=None)
            transfer.save()
        else:
            raise GatewayError(
                "context_transfer_uncertain",
                "A context part has uncertain delivery. The exact source and receipts "
                "are saved; restore/inspect that chat before resuming, "
                "without replaying it automatically.",
                409,
            )
    if data["acknowledged"]:
        await guarded()
        # Resumption also verifies the complete transcript when it was available.
        if data["signature"]:
            current = await worker.adapter.conversation_signature()
            if (
                current != data["signature"]
                and await worker.adapter.conversation_signature() != data["signature"]
            ):
                raise GatewayError(
                    "context_transfer_changed",
                    "The saved native context changed after the last receipt. "
                    "Automatic resumption is blocked.",
                    409,
                )

    receipt_request = request.model_copy(update={"tools": None, "tool_choice": None})
    receipt_request._website_search = False
    # ACK-only turns do not need extended thinking. Restore current user preference
    # before activation; never mutate shared configuration for other sessions.
    if hasattr(worker.adapter, "configure_thinking"):
        await worker.adapter.configure_thinking(False)
    transferred = False
    try:
        for number in range(data["acknowledged"] + 1, data["total"] + 1):
            await guarded()
            message = transfer.message(number)

            async def sending(number=number):
                await guarded()
                data.update(pending=number, state="pending")
                transfer.save()

            answer, chars = [], 0
            yield RetryNotice(number, "context_transfer_part")
            async with aclosing(
                service._generate_single(
                    worker,
                    message,
                    receipt_request,
                    request_id,
                    timings,
                    deadline,
                    verify_reuse=sending,
                    transfer_receipt=True,
                )
            ) as stream:
                async for item in stream:
                    if isinstance(item, RetryNotice):
                        yield item
                        continue
                    chars += len(item.text if isinstance(item, ReasoningDelta) else item)
                    if chars > 16000:
                        raise GatewayError(
                            "context_transfer_ack",
                            "The model did not return a bounded context receipt; "
                            "no task response was exposed.",
                            502,
                        )
                    if isinstance(item, str):
                        answer.append(item)
            if "".join(answer).strip() != transfer.ack(number):
                raise GatewayError(
                    "context_transfer_ack",
                    "The context receipt did not match its transfer, sequence and hash. "
                    "Continuation was blocked; original context remains saved.",
                    502,
                )
            await bind_first(number)
            if worker.page.url != url:
                raise GatewayError(
                    "context_transfer_changed",
                    "The native chat changed while receiving a context part.",
                    409,
                )
            data.update(acknowledged=number, pending=None, state="staging")
            # Native receipt verification before the next send is mandatory even
            # if a full virtual-list signature is unavailable.
            data["signature"] = None
            # Scanning the entire virtual transcript after EVERY part can itself
            # unmount/collapse the receipt. The immutable source and exact native
            # ACK chain bind intermediate parts; take one optional final signature.
            if number == data["total"]:
                try:
                    async with asyncio.timeout(min(3, max(0, deadline - perf_counter()))):
                        data["signature"] = await worker.adapter.conversation_signature()
                except Exception:
                    pass
            transfer.save()
            timings["context_transfer_acknowledged"] = number
        transferred = True
    finally:
        if hasattr(worker.adapter, "configure_thinking"):
            # Preserve cancellation; the next normal prepare also restores mode.
            if not asyncio.current_task().cancelling():
                try:
                    async with asyncio.timeout(max(0, deadline - perf_counter())):
                        await worker.adapter.configure_thinking()
                except Exception:
                    if transferred:
                        raise GatewayError(
                            "thinking_mode_unavailable",
                            "Context is saved, but the requested thinking mode could not be "
                            "restored. No substantive activation was sent.",
                            503,
                        ) from None

    await guarded()
    worker._transfer_signature = data["signature"]

    async def activating():
        await guarded()
        data["state"] = "activation_pending"
        transfer.save()

    yield RetryNotice(data["total"] + 1, "context_transfer_activate")
    try:
        async with aclosing(
            service._generate_single(
                worker,
                transfer.activation(harness_contract=bool(request.tools)),
                request,
                request_id,
                timings,
                deadline,
                verify_reuse=activating,
            )
        ) as stream:
            async for item in stream:
                yield item
    except GatewayError as error:
        # A guard failure before Send is proven unsent and can reconstruct.
        # Once Send starts, retain the conservative no-replay activation receipt.
        error.activation_uncertain = (
            data["state"] == "activation_pending"
            and worker.submission != SubmissionState.PRE_SUBMIT
        )
        if not error.activation_uncertain:
            data["state"] = "staging"
            transfer.save()
        raise
    data["state"] = "completed"
    transfer.save()
