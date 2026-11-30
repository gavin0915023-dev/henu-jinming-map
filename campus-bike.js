// Planar bicycle rigid body in metres. Two vertical ground probes determine
// grade; swept rays cover the frame, both wheels and the width of the bars.
const step=1/60,axle=1.08,halfWidth=.33,clamp=(v,l,h)=>Math.max(l,Math.min(h,v));
const nose=(x,z,a,s,w=0)=>[x+Math.sin(a)*s+Math.cos(a)*w,z-Math.cos(a)*s+Math.sin(a)*w];
export function bicycle({height,clear,traffic=()=>false}){
  let remainder=0,lastContact=-Infinity;
  const s={x:0,z:0,y:0,yaw:0,speed:0,steer:0,grade:0,lean:0,pitch:0,impact:0,hits:0,travel:0,blocked:false};
  function floor(x,z,yaw){
    const front=height(...nose(x,z,yaw,axle/2)),rear=height(...nose(x,z,yaw,-axle/2));
    return {y:(front+rear)/2,grade:Math.atan2(front-rear,axle)};
  }
  function room(x,z,yaw,nx,nz,na){
    const going=Math.hypot(nx-x,nz-z)>.00001;
    for(const w of [-halfWidth,0,halfWidth]){
      const a=nose(x,z,yaw,-.68,w),b=nose(nx,nz,na,.78,w);
      if(!clear(a,b))return false;
      const old=nose(x,z,yaw,.78,w);
      if(going&&(!clear(old,b)||traffic(old,b)))return false;
    }
    return true;
  }
  function mount(x,z,yaw){
    if(!room(x,z,yaw,x,z,yaw)||traffic(nose(x,z,yaw,-.68),nose(x,z,yaw,.78)))return false;
    const f=floor(x,z,yaw);
    Object.assign(s,{x,z,y:f.y,yaw,speed:0,steer:0,grade:f.grade,lean:0,pitch:f.grade,impact:0,hits:0,travel:0,blocked:false});
    remainder=0;lastContact=-Infinity;return true;
  }
  function integrate({pedal=0,brake=0,steer=0}){
    const {x,z,yaw}=s,old=s.speed;
    const wanted=clamp(steer,-1,1)*(.59/(1+.065*s.speed));
    s.steer+=(wanted-s.steer)*(1-Math.exp(-8*step));
    const grade=floor(x,z,yaw).grade;
    const gravity=-9.81*Math.sin(grade),drive=2.65*clamp(pedal,0,1)/(1+s.speed*.12);
    const resist=.13+.0135*s.speed*s.speed+6.2*clamp(brake,0,1);
    s.speed=clamp(s.speed+(drive+gravity-resist)*step,0,10.5);
    const travel=(old+s.speed)*.5*step,turn=travel/axle*Math.tan(s.steer),na=yaw+turn;
    const [nx,nz]=nose(x,z,yaw+turn/2,travel),f=floor(nx,nz,na);
    s.impact=Math.max(0,s.impact-step*1.35);
    if(travel>.00001&&(!room(x,z,yaw,nx,nz,na)||Math.abs(f.grade)>.32||Math.abs(f.y-s.y)>Math.max(.11,travel*.35))){
      // Small substeps may briefly move closer to the same obstacle after a
      // stop. Rearm the impact cue only after the frame has left that contact.
      if(s.travel-lastContact>.35){s.impact=clamp(old/5,.28,1);s.hits++;lastContact=s.travel;}
      s.speed=0;s.blocked=true;
    }else if(travel>.00001){
      s.x=nx;s.z=nz;s.yaw=na;s.y=f.y;s.grade=f.grade;s.travel+=travel;s.blocked=false;
    }else if(!pedal)s.blocked=false;
    s.pitch+=(s.grade-s.pitch)*(1-Math.exp(-9*step));
    s.lean+=(clamp(-s.speed*s.speed*Math.tan(s.steer)/(9.81*axle),-.28,.28)-s.lean)*(1-Math.exp(-7*step));
  }
  return {state:s,mount,update(dt,input){
    remainder+=clamp(dt,0,.25);
    while(remainder+1e-9>=step){integrate(input);remainder-=step;}
    return s;
  }};
}

// Segment against an oriented bus footprint or the personal space of a walker.
export function trafficHit(a,b,world){
  if(!world)return false;
  const dx=b[0]-a[0],dz=b[1]-a[1],len=dx*dx+dz*dz;
  for(const p of world.people){
    if(!p.visible||Math.abs(p.x-a[0])>4||Math.abs(p.z-a[1])>4)continue;
    const t=len?clamp(((p.x-a[0])*dx+(p.z-a[1])*dz)/len,0,1):0;
    if(Math.hypot(p.x-a[0]-dx*t,p.z-a[1]-dz*t)<.41)return true;
  }
  for(const p of world.buses){
    if(Math.abs(p.x-a[0])>7||Math.abs(p.z-a[1])>7)continue;
    const c=Math.cos(p.yaw),s=Math.sin(p.yaw),x=a[0]-p.x,z=a[1]-p.z;
    let lo=0,hi=1;
    for(const [v,d,r] of [[x*c+z*s,dx*c+dz*s,1.14],[x*s-z*c,dx*s-dz*c,2.9]]){
      if(Math.abs(d)<1e-9){if(Math.abs(v)>r){lo=2;break;}continue;}
      const t=(-r-v)/d,u=(r-v)/d;lo=Math.max(lo,Math.min(t,u));hi=Math.min(hi,Math.max(t,u));
    }
    if(lo<=hi)return true;
  }
  return false;
}
