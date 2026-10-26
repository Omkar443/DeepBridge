"""Human-only desktop review. Decision travels on a private subprocess pipe."""

import asyncio
import json
import os
import subprocess
import sys


async def _review(proposal: dict, *, login=False) -> bool:
    process = await asyncio.create_subprocess_exec(
        sys.executable,
        "-m",
        "app.target_approval",
        *(["--login"] if login else []),
        stdin=asyncio.subprocess.PIPE,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.DEVNULL,
        **({"creationflags": subprocess.CREATE_NO_WINDOW} if os.name == "nt" else {}),
    )
    try:
        async with asyncio.timeout(1200 if login else 300):
            output, _ = await process.communicate(json.dumps(proposal).encode())
        return process.returncode == 0 and output.strip() == b"approved"
    except (TimeoutError, asyncio.CancelledError):
        if process.returncode is None:
            process.kill()
        await process.wait()
        raise


async def review_action(proposal: dict) -> bool:
    return await _review(proposal)


async def review_login(proposal: dict) -> bool:
    return await _review(proposal, login=True)


def main():
    import tkinter as tk
    from tkinter.scrolledtext import ScrolledText

    proposal = json.loads(sys.stdin.buffer.read(100000))
    root = tk.Tk()
    login = "--login" in sys.argv
    root.title("Harness — finish target login" if login else "Harness — approve ONE target action")
    root.geometry("780x540")
    root.attributes("-topmost", True)
    if login:
        # A background service must make the human login handoff discoverable.
        # Bring it forward once, then let Chromium remain usable while logging in.
        root.after(1500, lambda: root.attributes("-topmost", False))
        root.after(100, root.lift)
    tk.Label(
        root,
        text=(
            "Log in in the target Chromium window, then click Resume testing."
            if login
            else "Approve only if you requested this exact action."
        ),
    ).pack(pady=10)
    text = ScrolledText(root, wrap="word")
    text.pack(fill="both", expand=True, padx=12)
    text.insert("1.0", json.dumps(proposal, indent=2, ensure_ascii=False))
    text.configure(state="disabled")
    approved = False

    def decide():
        nonlocal approved
        approved = True
        root.destroy()

    tk.Button(root, text="Resume testing" if login else "Approve once", command=decide).pack(
        side="left", padx=20, pady=12
    )
    tk.Button(root, text="Pause" if login else "Deny", command=root.destroy).pack(
        side="right", padx=20, pady=12
    )
    root.after(1190000 if login else 290000, root.destroy)
    root.mainloop()
    print("approved" if approved else "denied")


if __name__ == "__main__":
    main()
