"""Editable turntable scene, added only after exporting the rest-pose game model."""
import math
import os
import json
import bpy
from mathutils import Quaternion, Vector


def add_reference_boards(scene, directory):
    # These are the supplied perspective screenshots, kept beside the model
    # as optional comparison boards; they are never part of the rendered GLB.
    sources=[('01-front.png','01 · Front reference',-.92,0.),
             ('02-back.png','02 · Rear reference',.92,math.pi)]
    available=[(os.path.join(directory,'references',file),name,x,rz) for file,name,x,rz in sources
               if os.path.isfile(os.path.join(directory,'references',file))]
    if not available:
        return
    collection=bpy.data.collections.new('References · 正背参考（默认隐藏）')
    scene.collection.children.link(collection)
    collection.hide_render=True
    for path,name,x,rz in available:
        im=bpy.data.images.load(path,check_existing=True)
        im.name=name
        im.pack()
        obj=bpy.data.objects.new(name,None)
        collection.objects.link(obj)
        obj.empty_display_type='IMAGE'
        obj.data=im
        obj.empty_display_size=1.86
        obj.empty_image_side='FRONT'
        obj.location=(x,.16,.85)
        obj.rotation_euler=(math.pi*.5,0,rz)
        obj.hide_render=True
        obj['reference_note']='造型对照用的透视截图；不是正交建模图。'
    bpy.context.view_layer.layer_collection.children[collection.name].hide_viewport=True


def render_studio_views(directory):
    scene=bpy.context.scene
    old_cam,old_path=scene.camera,scene.render.filepath
    os.makedirs(directory,exist_ok=True)
    try:
        for camera,filename in [('03 · Three quarter','Elysia-Studio.png'),('04 · Portrait','Elysia-Portrait.png')]:
            scene.camera=bpy.data.objects[camera]
            scene.render.filepath=os.path.abspath(os.path.join(directory,filename))
            bpy.ops.render.render(write_still=True)
    finally:
        scene.camera, scene.render.filepath=old_cam, old_path


def save_studio(rig, directory):
    scene = bpy.context.scene
    scene.render.engine = 'CYCLES'
    scene.cycles.samples = 12
    scene.cycles.use_denoising = True
    scene.render.resolution_x, scene.render.resolution_y = 760, 1000
    scene.render.resolution_percentage = 100
    scene.view_settings.view_transform = 'Standard'
    studio = bpy.data.collections.new('Studio · cameras and softboxes')
    scene.collection.children.link(studio)
    def aim(obj, point):
        obj.rotation_euler = (Vector(point)-obj.location).to_track_quat('-Z', 'Y').to_euler()

    world = bpy.data.worlds.new('Lilac grey studio')
    scene.world = world
    world.use_nodes = True
    tree = world.node_tree
    fill = tree.nodes.get('Background')
    fill.inputs['Color'].default_value = (1., .93, .98, 1.)
    fill.inputs['Strength'].default_value = .61
    backdrop = tree.nodes.new('ShaderNodeBackground')
    backdrop.inputs['Color'].default_value = (.070, .060, .089, 1.)
    mix = tree.nodes.new('ShaderNodeMixShader')
    tree.links.new(tree.nodes.new('ShaderNodeLightPath').outputs['Is Camera Ray'], mix.inputs[0])
    tree.links.new(fill.outputs[0], mix.inputs[1])
    tree.links.new(backdrop.outputs[0], mix.inputs[2])
    tree.links.new(mix.outputs[0], tree.nodes.get('World Output').inputs['Surface'])

    for name, loc, watts, size, tint in [
        ('Softbox · key', (-1.6, -2.6, 3.1), 68, 2.3, (1.,.95,.92)),
        ('Softbox · fill', (1.7, -1.5, 2.0), 24, 2.0, (.90,.93,1.)),
        ('Softbox · rim', (1.1, 2.6, 2.7), 52, 2.4, (1.,.88,.94))]:
        lamp = bpy.data.lights.new(name, 'AREA')
        lamp.energy, lamp.shape, lamp.size, lamp.color = watts, 'DISK', size, tint
        obj = bpy.data.objects.new(name, lamp)
        studio.objects.link(obj)
        obj.location = loc
        aim(obj, (0, 0, 1.02))

    # Cycles renders both sides; the GLB uses single-sided inverted hulls.
    for mat in bpy.data.materials:
        if not mat.name.startswith('Mat_Outline_'):
            continue
        nodes, links = mat.node_tree.nodes, mat.node_tree.links
        mix = nodes.new('ShaderNodeMixShader')
        links.new(nodes.new('ShaderNodeNewGeometry').outputs['Backfacing'], mix.inputs[0])
        links.new(next(n for n in nodes if n.type == 'EMISSION').outputs[0], mix.inputs[1])
        links.new(nodes.new('ShaderNodeBsdfTransparent').outputs[0], mix.inputs[2])
        links.new(mix.outputs[0], next(n for n in nodes if n.type == 'OUTPUT_MATERIAL').inputs['Surface'])
    for obj in scene.objects:
        if obj.name.endswith('_Outline'):
            obj.visible_shadow = False
        if obj.type == 'MESH':
            # Keep one-sided ink from occluding its source in solid modelling mode.
            obj.show_all_edges = False

    with open(os.path.join(os.path.dirname(__file__), 'elysia_pose.json'), encoding='utf-8') as file:
        portrait_pose = json.load(file)
    for name,(pitch, tilt) in portrait_pose.items():
        bone = rig.pose.bones[name]
        basis = bone.bone.matrix_local.to_quaternion()
        turn=Quaternion((1,0,0),math.radians(pitch)) @ Quaternion((0,1,0),math.radians(tilt))
        bone.rotation_quaternion = basis.inverted() @ turn @ basis

    for name, loc, target, scale in [
        ('01 · Front', (0,-3,.90), (0,.025,.824), 1.82),
        ('02 · Rear', (0,3,.90), (0,.03,.824), 1.82),
        ('03 · Three quarter', (-1.23,-2.72,.94), (0,.035,.824), 1.82),
        ('04 · Portrait', (.045,-2.1,1.49), (0,-.01,1.45), .46)]:
        data = bpy.data.cameras.new(name)
        data.type, data.ortho_scale = 'ORTHO', scale
        camera = bpy.data.objects.new(name, data)
        studio.objects.link(camera)
        camera.location = loc
        aim(camera, target)
        if not scene.camera:
            scene.camera = camera

    add_reference_boards(scene,directory)
    bpy.ops.object.select_all(action='DESELECT')
    rig.select_set(True)
    bpy.context.view_layer.objects.active = rig
    for screen in bpy.data.screens:
        for area in screen.areas:
            if area.type == 'VIEW_3D':
                space = area.spaces.active
                space.overlay.show_overlays = False
                space.shading.color_type = 'TEXTURE'
                space.shading.show_backface_culling = True
                space.region_3d.view_distance = 2.65
                space.region_3d.view_location = (0,0,.84)
                space.region_3d.view_rotation = scene.camera.rotation_euler.to_quaternion()
                space.region_3d.view_perspective = 'ORTHO'
    bpy.context.preferences.filepaths.save_version = 0
    bpy.ops.file.pack_all()
    bpy.ops.wm.save_as_mainfile(filepath=os.path.join(directory, 'Elysia-Ego.blend'), compress=True)
