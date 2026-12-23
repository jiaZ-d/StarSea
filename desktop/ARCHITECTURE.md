# 开发者导览

## 一个世界如何运行

1. main.py 创建 Qt 事件循环并展示 home.py 的主菜单。storage.py 为每个世界管理独立目录和进程锁。游戏副本和体验入口共享同一套 Session。
2. game.py 的 Session.advance 按时间、倍速和旅程的小时进度分配模拟预算。simulation.py 的 World.step 交给 evolution.py 结算。规则、气候、地质、生态和社会共用同一世界坐标，年代步长随阶段变化。
3. 生态由 ecology、foodweb、intent 处理。聚落、代际、贸易和冲突涉及 civic、residents、genealogy、economy、journeys、skirmish。仙侠体系和附属岛屿见 firmament、territory。chronicle 写入事实，等候仅观察新事件，不改变模拟结果。
4. advisor 负责兼容模型请求，wishes 校验分段提案，vision 和 creation 处理生长与造物，dynamics 解释有限的数学表达式。模型输出只允许经过校验的数据，生成文本不能替代模拟事实。
5. view、stream、shaders 管理 OpenGL 视图、地形块和相机。fauna、morph、forest、housing 等依据当前数据生成可见对象。动画时间和演化时间分开，暂停时仍可移动观察。
6. World.snapshot 和 World.load 保存及恢复状态，timeline 管理检查点和回退备份。变更结构时需兼容旧存档，校验范围、数组与未识别字段，并比较存读档前后的下一步结果。

## 修改时先验证

在独立空目录中创建 Session，固定种子和法则，比较不干预、干预、回退复演三条路径。观察器不能改变世界随机状态。测试模拟逻辑请用临时目录，渲染检查请使用离屏窗口。具体命令见 [贡献说明](../CONTRIBUTING.md)。
