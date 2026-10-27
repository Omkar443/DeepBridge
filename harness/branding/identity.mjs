export const PRODUCT_NAME='DeepBridge Harness';
export const TAGLINE='Your workspace for focused, connected work.';
// One bridge drawing is shared by sidebar, welcome screen, favicon and README.
export const BRIDGE_PATH='M2 49H98M2 56H98M24 49V77M76 49V77M50 6V56M36 28V49M64 28V49M2 49C22 49 36 29 50 6C64 29 78 49 98 49';
export function productTitle(value) {
  if(value==='DeepSeek Harness')return PRODUCT_NAME;
  const suffix=' — DeepSeek Harness';
  return value.endsWith(suffix)?value.slice(0,-suffix.length)+' — '+PRODUCT_NAME:value;
}
export function bridgeSVG(tile=false) {
  return '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 100 84">'+
    (tile?'<rect width="100" height="84" rx="15" fill="#202124"/>':'')+
    '<path d="'+BRIDGE_PATH+'" fill="none" stroke="'+(tile?'#f5f5f5':'currentColor')+'" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round"/></svg>';
}
