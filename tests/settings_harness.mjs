// Hook driver for fault injection; installed-SDK browser checks cover rendering.
import {createSettingsUI} from '../harness/operations/ui.mjs';
export function mountSettings(install,extras=[]) {
  const values=[],deps=[],cleanups=[];let cursor=0,effects=[],Component;
  const h=(type,props,...children)=>({type,props:props||{},children});
  const React={createElement:h,Fragment:Symbol('fragment'),cloneElement:(node,props)=>({...node,props:{...node.props,...props}}),
    useState(initial){const i=cursor++;if(!(i in values))values[i]=typeof initial==='function'?initial():initial;return[values[i],v=>values[i]=typeof v==='function'?v(values[i]):v];},
    useRef(initial){const i=cursor++;return values[i]??={current:initial};},
    useEffect(fn,next){const i=cursor++;if(!deps[i]||!next||next.some((v,n)=>v!==deps[i][n])){deps[i]=next;effects.push(()=>{cleanups[i]?.();cleanups[i]=fn();});}}};
  install({slots:{inject:(_name,fn)=>fn(),register:(_definition,view)=>{Component=view;}}},React,createSettingsUI(React),...extras);
  return {render(){cursor=0;const tree=Component({close(){}});const pending=effects;effects=[];pending.forEach(fn=>fn());return tree;},
    unmount(){cleanups.forEach(fn=>fn?.());},React,ui:createSettingsUI(React)};
}
export function nodes(tree,result=[]) {if(tree&&typeof tree==='object'&&'type'in tree){result.push(tree);for(const node of tree.children.flat(Infinity))nodes(node,result);}return result;}
export const text=tree=>nodes(tree).flatMap(n=>n.children.filter(v=>typeof v==='string')).join(' ');
export const button=(tree,label)=>nodes(tree).find(n=>n.type==='button'&&n.children[0]===label);
export const settle=()=>new Promise(resolve=>setImmediate(resolve));
