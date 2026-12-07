# 爱莉希雅｜真我·人之律者

依据正、背两张参考截图制作的角色造型研究。左腿承重，右膝微收、脚尖向前轻点；右手抬起邀请，左手自然落下。待机时肩胸、手腕、手指和发梢随呼吸轻动。侧面和被头发挡住的部分是建模推断。

![新旧站姿正面对照](Elysia-Pose-Compare.jpg)

[看五秒待机动图](Elysia-Idle.gif) · [看正面、背面与脸部](Elysia-Views.jpg) · [看斜侧全身](Elysia-Studio.png) · [看面部近景](Elysia-Portrait.png)

- [Elysia-Viewer.html](Elysia-Viewer.html)：下载后双击即可离线旋转、缩放和切换视角。可以暂停或播放动作；“绑定姿势”切换到中立原姿。启用系统“减少动态效果”时默认暂停。
- [Elysia-Ego.glb](Elysia-Ego.glb)：含材质、贴图、眨眼与微笑形态键。文件默认呈现邀请站姿，内含可独立播放的五秒循环动作 `Invitation_Idle`。中立绑定仍保留，方便继续做动作。
- [Elysia-Ego.blend](Elysia-Ego.blend)：可用 Blender 4.5 编辑。打开时间轴即可播放或修改动作（24 帧/秒，第 1 至 121 帧首尾相接）。骨架共 92 根骨骼，包括十指各三节，以及两侧手肘和前臂的形变辅助骨。后发、头纱、头饰、手套、靴、裙片和金饰可以分开选；贴图已打包。场景内设有正面、背面、斜侧和肖像四个相机。

两张原始截图保存在 **references/**，也打包在工程的 **References · 正背参考（默认隐藏）** 集合内。需要对照时，打开该集合的小眼睛并启用视图叠加；参考图不会进入渲染或 GLB。

造型保留了斜刘海、偏向一侧的及小腿长发、单侧花饰和折扇头纱，以及露肩衣身、深紫短裤、分开的前摆、紫色靴结和金色腰坠。本目录是独立展示版，地图运行时使用的角色文件没有改变。

要重新生成模型，从项目根目录用 Blender 运行 `scripts/blender/build_elysia_study.py`，再运行 `node scripts/blender/preview_elysia.mjs` 打包离线查看页。姿势参数在 `scripts/blender/elysia_pose.json`；`node scripts/blender/capture_elysia.mjs --motion` 可以从该查看页检验动作并生成动图。
