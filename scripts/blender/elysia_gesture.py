"""An editable invitation gesture, solved in character space (Z up, -Y forward)."""
import json
import math
import struct
from pathlib import Path

import bpy
from mathutils import Euler, Matrix, Quaternion, Vector


DIGITS = ('thumb', 'index', 'middle', 'ring', 'pinky')
SIDES = (('left', 1.), ('right', -1.))
FPS, DURATION = 24, 120
IDLE = 'Invitation_Idle'
rad = math.radians


def hand_shape(side):
    wrist = Vector((side*.362, -.020, .928))
    knuckle = Vector((side*.400, -.036, .874))
    forward = (knuckle-wrist).normalized()
    normal = Vector((-side*.50, -.78, -.25))
    normal = (normal-forward*normal.dot(forward)).normalized()
    across = forward.cross(normal)*side  # thumb toward negative, little finger toward positive
    chains = {}
    for name, offset, stagger, length, splay, curl, radius in (
        ('index', -.0152, -.0025, .046, -.13, .16, .0048),
        ('middle', -.0048, .000, .049, -.015, .22, .0050),
        ('ring', .0056, -.002, .045, .09, .29, .0047),
        ('pinky', .0149, -.009, .036, .21, .36, .0041),
    ):
        p = knuckle + across*offset + forward*stagger
        points = [p]
        for fraction, bend in ((.44,.06),(.32,.52),(.24,1.0)):
            d = (forward+across*splay+normal*curl*bend).normalized()
            points.append(points[-1]+length*fraction*d)
        chains[name] = (points, radius)
    base = wrist.lerp(knuckle,.43)-across*.013+normal*.003
    thumb = [base]
    for length, f, a, n in ((.021,.61,-.60,.34),(.016,.76,-.51,.32),(.014,.91,-.23,.39)):
        thumb.append(thumb[-1]+length*(forward*f+across*a+normal*n).normalized())
    chains['thumb'] = (thumb,.0056)
    return wrist,knuckle,forward,normal,across,chains


def _axes(direction, guide):
    a = direction.normalized()
    b = (guide-a*a.dot(guide)).normalized()
    return Matrix((a,b,a.cross(b))).transposed().to_quaternion()


def _map(first, guide, desired, desired_guide):
    return _axes(desired,desired_guide) @ _axes(first,guide).inverted()


class Gesture:
    """Forward kinematics in memory, so the editable keys and both targets agree."""
    def __init__(self, rig):
        self.rig = rig
        self.config = json.loads(Path(__file__).with_name('elysia_pose.json').read_text(encoding='utf8'))
        self.rest = {b.name:b.matrix_local.copy() for b in rig.data.bones}
        self.parent = {b.name:b.parent.name if b.parent else None for b in rig.data.bones}
        self.relative = {n:self.rest[p].inverted() @ m if (p:=self.parent[n]) else m for n,m in self.rest.items()}
        self.dirs = {b.name:b.tail_local-b.head_local for b in rig.data.bones}
        soles = bpy.data.objects['Elysia_Shoes'].data.vertices
        self.soles = {tag:[v.co.copy() for v in soles if v.co.x*sgn>0 and v.co.z<.062] for tag,sgn in SIDES}

    def before(self, n):
        p = self.parent[n]
        return self.world[p] @ self.relative[n] if p else self.relative[n]

    def put(self,n,q,loc=None):
        self.rot[n] = q.normalized()
        self.world[n] = self.before(n) @ Matrix.LocRotScale(loc,q,None)

    def in_rest_axes(self,n,q):
        r = self.rest[n].to_quaternion()
        self.put(n,r.inverted() @ q @ r)

    def absolute(self,n,delta):
        self.put(n,self.before(n).to_quaternion().inverted() @ delta @ self.rest[n].to_quaternion())

    def solve(self, upper, lower, end, pole, wrist=None):
        a,b = self.dirs[upper],self.dirs[lower]
        root = self.before(upper).translation
        axis = (end-root).normalized()
        dist = (end-root).length
        if dist > a.length+b.length+.0001:
            raise ValueError(f'{upper}: target beyond reach by {dist-a.length-b.length:.4f} m')
        along=(a.length_squared-b.length_squared+dist*dist)/(2*dist)
        height=math.sqrt(max(0.,a.length_squared-along*along))
        off=pole-root
        joint=root+axis*along+(off-axis*off.dot(axis)).normalized()*height
        u,v=joint-root,end-joint
        ref,hinge=a.cross(b).normalized(),u.cross(v).normalized()
        upper_turn=_map(a,ref,u,hinge)
        self.absolute(upper,upper_turn)
        swing=_map(b,ref,v,hinge)
        self.absolute(lower,swing)
        if wrist:
            # Preserve elbow volume through the bend. The radius rolls towards
            # the wrist, while the surface at the elbow follows just the hinge.
            side=upper.split('_')[0]
            self.absolute(side+'_elbow_fold',upper_turn.slerp(swing,.5))
            self.absolute(side+'_forearm_roll',swing.slerp(_map(b,wrist[0],v,wrist[1]),.88))

    def sample(self, t):
        cfg=self.config
        self.world,self.rot={},{}
        breath=math.sin(t); settle=math.sin(t-.72)-math.sin(-.72)
        drift=math.sin(t-1.12)-math.sin(-1.12)
        root=Vector(cfg['pelvis_offset'])+Vector((.0008*drift,0,.00045*breath))
        local_root=self.rest['hips'].to_quaternion().inverted() @ root
        for n,angles in cfg['body_angles_xyz'].items():
            x,y,z=angles
            if n=='spine': x-=.46*breath
            if n=='chest': x-=1.12*breath; y+=.38*settle
            if n=='neck': x+=.44*breath
            if n=='head': x+=.38*settle; z+=.76*drift
            if n.endswith('shoulder'): y+=(.65 if n=='right_shoulder' else -.52)*breath
            q=Euler(tuple(map(rad,(x,y,z))),'XYZ').to_quaternion()
            if n=='hips':
                r=self.rest[n].to_quaternion()
                self.put(n,r.inverted() @ q @ r,local_root)
            else: self.in_rest_axes(n,q)
        for tag,side in SIDES:
            n=lambda suffix: tag+'_'+suffix
            arm,foot=cfg['arms'][tag],cfg['feet'][tag]
            reach=Vector(arm['wrist'])
            reach+=Vector((-.003*settle,-.003*drift,.006*breath)) if tag=='right' else Vector((.002*drift,.001*breath,.002*settle))
            _,_,f,palm,_,digits=hand_shape(side)
            direction=Vector(arm['finger_direction'])
            normal=Vector(arm['palm_normal'])
            direction.z+=.035*settle if tag=='right' else 0.
            self.solve(n('upper_arm'),n('lower_arm'),reach,Vector(arm['elbow_pole']),(palm,normal))
            self.absolute(n('hand'),_map(f,palm,direction,normal))
            for idx,name in enumerate(DIGITS):
                pts,_=digits[name]
                bend=arm['curls'][idx]+(1.35 if tag=='right' else .65)*settle
                for j,strength in enumerate((.43,.82,.52)):
                    v=pts[j+1]-pts[j]
                    q=Quaternion(v.cross(palm).normalized(),rad(bend*strength))
                    if j==0: q=Quaternion(palm,rad(-side*arm['spreads'][idx])) @ q
                    self.in_rest_axes(n(name+'_'+str(j+1)),q)

            fq=Euler((rad(foot['pitch']),0,rad(foot['yaw'])),'XYZ').to_quaternion()
            ah=self.rest[n('foot')].translation
            h=-min((fq @ (p-ah)).z for p in self.soles[tag])
            ankle=Vector((*foot['ankle_xy'],h))
            self.solve(n('upper_leg'),n('lower_leg'),ankle,Vector(foot['knee_pole']))
            self.absolute(n('foot'),fq)
        # Let the long locks fall towards gravity when the head inclines.
        for tag,w in (('l',1.),('c',.85),('r',.72)):
            for j,weight in enumerate((.68,.27,.08),1):
                self.in_rest_axes('hair_back_'+tag+'_'+str(j),Euler((rad(-1.5+.38*drift)*weight,rad(5.2+.85*drift)*w*weight,rad(1.5+.6*settle)*weight)).to_quaternion())
        # Front silk follows the forward thigh, with less rotation towards the bearing leg.
        for tag,deg in (('fr',-21),('f',-16),('fl',-9)):
            self.in_rest_axes('skirt_'+tag+'_1',Euler((rad(deg),0,0)).to_quaternion())
        return local_root, self.rot


def animate(rig):
    scene=bpy.context.scene
    scene.render.fps=FPS
    scene.frame_start,scene.frame_end=1,DURATION+1
    solver=Gesture(rig)
    previous={}
    for frame in range(1,DURATION+2,10):
        loc,rot=solver.sample(math.tau*(frame-1)/DURATION)
        hips=rig.pose.bones['hips']
        hips.location=loc
        hips.keyframe_insert(data_path='location',frame=frame,group='hips')
        for n,q in rot.items():
            if n in previous: q.make_compatible(previous[n])
            previous[n]=q.copy()
            b=rig.pose.bones[n]
            b.rotation_mode='QUATERNION'
            b.rotation_quaternion=q
            b.keyframe_insert(data_path='rotation_quaternion',frame=frame,group=n)
    action=rig.animation_data.action
    action.name=IDLE
    for curve in action.fcurves:
        for key in curve.keyframe_points:
            key.handle_left_type=key.handle_right_type='AUTO_CLAMPED'
        curve.modifiers.new('CYCLES')
    scene.timeline_markers.new('Invitation',frame=1)
    scene.timeline_markers.new('Inhale',frame=31)
    scene.timeline_markers.new('Exhale',frame=91)
    scene.frame_set(1)
    bpy.context.view_layer.update()


def set_glb_opening_pose(path):
    # The exporter writes inverse binds and neutral joint defaults. Preserve the
    # binds, but make frame zero visible even in viewers that never start a clip.
    file=Path(path)
    blob=file.read_bytes()
    n=struct.unpack_from('<I',blob,12)[0]
    g=json.loads(blob[20:20+n]); tail=blob[20+n:]; raw=memoryview(tail)[8:]
    clip,=g['animations']
    clip['name']=IDLE
    for channel in clip['channels']:
        target=channel['target']
        key=target['path']
        if key not in ('rotation','translation','scale'): continue
        node=g['nodes'][target['node']]
        s=clip['samplers'][channel['sampler']]
        a=g['accessors'][s['output']]; v=g['bufferViews'][a['bufferView']]
        assert a['componentType']==5126 and s.get('interpolation','LINEAR')!='CUBICSPLINE'
        values=list(struct.unpack_from('<'+('4f' if key=='rotation' else '3f'),raw,v.get('byteOffset',0)+a.get('byteOffset',0)))
        neutral=node.get(key,{'rotation':[0,0,0,1],'translation':[0,0,0],'scale':[1,1,1]}[key])
        if max(abs(x-y) for x,y in zip(values,neutral))>1.e-6:
            node.setdefault('extras',{}).setdefault('neutral',{})[key]=neutral
            node[key]=values
    tree=json.dumps(g,ensure_ascii=False,separators=(',',':')).encode('utf8')
    tree+=b' '*(-len(tree)%4)
    file.write_bytes(struct.pack('<4sIIII',b'glTF',2,20+len(tree)+len(tail),len(tree),0x4E4F534A)+tree+tail)
