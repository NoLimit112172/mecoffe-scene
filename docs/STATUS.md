# 当前状态

更新于 2026-12-08，对应 main `cfe631b`（PR #6 合并后）。本页取代各期交付记录里的“状态”说法；过去的交付记录只作历史参考，内容与本页冲突时以本页为准。

## 这个仓库是什么

MeCoffe 校园场景沙盘：把团队 social-sim（OASIS）的人物、关系和运行结果放到校园地图上展示，并提供离线建图程序。前端基于 YuLan-OneSim 的 Vue 前端改造（Three.js 三维、MapLibre GIS、PixiJS 二维），建图和适配器只用 Python 标准库。**人物位置、楼门和走路路线都是展示示意，OASIS 没有位置数据，不参与模拟决策。**

## 已在 main 上、已上线

公开网站 <https://nolimit112172.github.io/mecoffe-scene/> 由 `.github/workflows/pages.yml` 在 main 每次 push 后自动发布（最近一次 2026-11-30 成功）。

| 方面 | 现状 | 细节 |
| --- | --- | --- |
| 三维校园 `/mecoffe3d` | 中科大高新校区 OSM 楼栋与道路、YuLan 立面和屋顶、运动场与湖、周边马路、VALID 写实人物、人物进楼、日夜光照、门洞楼（1–3 号楼、学生食堂 A/B 区） | [三维视觉](campus3d-visual-delivery.md)、[人物进楼](indoor-presentation.md)、[运动场与水域](terrain-sports-rules.md) |
| GIS `/mecoffe-gis` | MapLibre 6.16.0，离线矢量图层，可切 OSM 底图 | [GIS 架构](gis-architecture.md) |
| 二维沙盘 `/mecoffe` | 旧版页面，保持原行为 | README |
| 三种数据模式 | 新版演示（revision 3 快照 + 规则脚本，不是 OASIS 结果）、关系网络、历史回放（原运行 23/30 天完整） | README「统计口径」 |
| 素材库 `/mecoffe3d/assets` | 本地 349 项，Pages 公开 233 项（不含完整 Rocketbox） | [素材库](asset-library-delivery.md)、[部署](pages-deployment.md) |
| 场景清单 | `ustc-history`、`nus-hourly`；目录 `scenarios/index.json` 自动生成 | [地图输入契约](map-input-contract.md) |

## 场景服务与建图（M15 及之后）

- **SceneResult v3**：配置时一次算好人物和门店在哪栋楼，三维/GIS 只核对和展示，不重新分楼。楼栋用途分为主用途和楼内服务（20 类，规则 `auto-evidence.2`）。见 [用途分类](function-taxonomy-v2.md)、[场景接口草案](scene-interface-draft.md)。
- **正式地图**：`data/maps/ustc-gaoxin/1`、`/2`，逐字节可复现。
- **离线建图 `physical_map`**：输入调用方确认的多边形范围，输出地图包；质量规则 `scope-quality.1` 只统计范围内楼栋入口。已加空间索引提速（PR #2）。见 [实时建图第 1 批](realtime-map-batch1-delivery.md)、[范围质量](scope-quality-delivery.md)、[提速](physical-map-speed-delivery.md)。
- **门洞楼**（PR #4、#6）：识别 `tunnel=building_passage` 等标签，无标签的穿楼道路列为待确认；中科大的 5 处已人工确认（`data/osm/ustc_gaoxin.passage-decisions.json`）。宽度和净空是默认值，不是实测。
- **运行包 `packages/scene-service`**：版本 **0.2.2**。下游使用自动建图时必须升级到 0.2.2，0.2.0 会把新 ready 地图判成 `MAP_NOT_READY`。见 [运行包](milestone15-batch7-delivery.md)、[离线建图工具](scene-builder-offline.md)、[拆分产物](scene-split-release.md)。

## 和团队 social-sim 的对接

| 项目 | 状态 |
| --- | --- |
| 嵌入包 `/scene/`（`build:embed` / `build:split`） | 场景侧完成；配置预览和终态回放已由团队接入 |
| 团队场景页读取 SceneResult 的 `map_ref` | 场景侧完成（M15 第十批）；团队前端无需改接线 |
| 运行中实时展示（M14） | 场景侧已实现并用合成 mock 验证；**团队后端接口仍是草案，未实现**，路径待 Alemax067 确认。见 [实时接口草案](live-run-contract.md) |
| 运行中打开场景的按钮 | 团队待补（在进度区复用 SceneButton） |
| 门洞确认按钮、GAMA 沙盘和二维标准地图适配 | 团队仓库待做 |

接入说明见 [social-sim 接入](social-sim-integration.md)、[接入检查清单](scene-integration-checklist.md)。

## 进行中 / 待办

- **PR #5 Overture 补楼**（`feat/overture-buildings`）：用 Overture Maps 补 OSM 缺的楼和高度，OSM 优先。尚未合并；原 base 是已合并的 `feat/building-passages`，需改到 main。
- 历史回放仍对应失败的原运行（23/30 天完整，第 24 天部分）；revision 3 网络还没有配套的 OASIS 轨迹，拿到后重建，不补造数据。
- 地图输入契约、场景接口仍是草案，待调度器/后端负责人确认。

## 测试

最近一次全量（PR #6）：Python 适配器 220 项、scripts 37 项（1 项跳过）、前端 419 项全部通过。运行方式见 README「测试」，VS Code 任务 **MeCoffe：运行全部测试**。

## 历史交付记录

以下文件按时间记录每期做了什么、当时的分支和验收截图位置。里面“未推送”“未发布”“本地分支”等说法只描述当时，相关改动现在都已在 main。

- 2026-11-03：[阶段 1](phase1-delivery.md)、[三维视觉](campus3d-visual-delivery.md)、[建成区与周边道路](campus3d-polish-delivery.md)、[素材库（里程碑 1–3）](asset-library-delivery.md)、[VS Code（里程碑 4）](vscode-project-delivery.md)、[里程碑 5](milestone5-delivery.md)
- 2026-11-04：[里程碑 6](milestone6-report.md)、[7（Pages）](milestone7-delivery.md)、[8（GIS）](milestone8-delivery.md)、[9（进楼）](milestone9-delivery.md) 及[修正](milestone9-fixes.md)
- 2026-11-07～09：[里程碑 10](milestone10-delivery.md)、[11](milestone11-delivery.md)、[12](milestone12-delivery.md)、[13](milestone13-delivery.md)、[14（实时）](milestone14-delivery.md)
- 2026-11-10～13：M15 [第一批](milestone15-delivery.md)、[第二批](milestone15-render-delivery.md)、[第三批](milestone15-batch3-delivery.md)、[第四批](milestone15-batch4-delivery.md)、[第五批](milestone15-batch5-delivery.md)、[第六批](milestone15-batch6-delivery.md)、[第七批](milestone15-batch7-delivery.md)、[第九批](milestone15-batch9-delivery.md)、[第十批](milestone15-batch10-delivery.md)
- 2026-11-12～15：[实时建图第 1 批](realtime-map-batch1-delivery.md)、[楼名显示](scene-placement-building-names-delivery.md)、[physical-map 提速](physical-map-speed-delivery.md)、[范围质量](scope-quality-delivery.md)
- 其他：[2026-11-02 同步核对](source-sync-20261102.md)、[人物库](rocketbox-library.md)、[Rocketbox 试用](rocketbox-trial.md)、[素材文件](asset-library-files.md)、[校区边界与素材](campus-boundary-assets.md)
