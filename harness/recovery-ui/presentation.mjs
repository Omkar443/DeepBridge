export function installRecoveryUI(ctx,React,labels) {
  const kind='deepbridge-recovery';
  const valid=value=>value && Object.hasOwn(labels,value.reason) &&
    Number.isSafeInteger(value.attempt) && value.attempt>=1 && value.attempt<=
      (value.reason==='context_transfer_part' ? 512 :
        value.reason==='context_transfer_activate' ? 513 : 128);
  ctx.uiConversation.events.register({kind,target:'chat',
    match:event=>event.type==='deepbridge/recovery' && valid(event.data) ?
      {id:String(event.seq),role:'start'} : null,
    start:(_context,match)=>({seq:match.event.seq,...match.event.data}),
    update:context=>context.state,
    buildViewNode:context=>context.state ? {key:context.key,kind,id:context.id,target:'chat',
      anchorSeq:context.state.seq,location:context.start?.location ?? {kind:'unresolved'},
      visibility:'visible',data:context.state} : null});
  function RecoveryRow({node}) {
    if (!valid(node?.data)) return null;
    return React.createElement('div',{'data-deepbridge-recovery':node.data.reason,
      role:'note','aria-label':'DeepBridge recovery',style:{fontSize:13,lineHeight:'20px',
        padding:'6px 12px',borderLeft:'2px solid var(--dsw-alias-brand-primary, #4d6bfe)',
        color:'var(--dsw-alias-label-secondary, #777)',whiteSpace:'pre-wrap'}},
      'DeepBridge recovery: '+labels[node.data.reason]+
      (node.data.attempt>1 ? ' (attempt '+node.data.attempt+')' : ''));
  }
  ctx.slots.inject('conversation.chat.node',()=>ctx.slots.register({name:'conversation.chat.node',
    key:kind},RecoveryRow));
}
