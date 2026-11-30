import {bounds,contains} from './walking-space.js';
export function streetLamps(data){
  const obstacles=[...data.building.map(r=>r[0]),...data.water,...data.sport.map(r=>r[0])].map(p=>[bounds(p),p]);
  const sites=[];
  for(const [p,w,,kind,bridge] of data.road){
    if(bridge||w<4||!['service','unclassified','pedestrian'].includes(kind))continue;
    for(let j=1;j<p.length;j++){
      const [a,b]=[p[j-1],p[j]],dx=b[0]-a[0],dz=b[1]-a[1],len=Math.hypot(dx,dz);
      if(len<28)continue;
      for(let s=16;s<len-8&&sites.length<135;s+=47){
        const sign=sites.length%2?1:-1,nx=-dz/len*sign,nz=dx/len*sign;
        const x=a[0]+dx*s/len+nx*(w/2+1.6),z=a[1]+dz*s/len+nz*(w/2+1.6);
        if(!contains(x,z,data.boundary)||sites.some(p=>Math.hypot(p.x-x,p.z-z)<27))continue;
        if(obstacles.some(([[l,n,r,v],ring])=>x>l-.9&&x<r+.9&&z>n-.9&&z<v+.9&&
          [[x,z],[x-.9,z],[x+.9,z],[x,z-.9],[x,z+.9]].some(q=>contains(...q,ring))))continue;
        sites.push({x,z,nx,nz,dx:dx/len,dz:dz/len});
      }
    }
  }
  return sites;
}
