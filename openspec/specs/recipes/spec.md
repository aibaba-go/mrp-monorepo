# recipes Specification

## Purpose

产品怎样制造：用什么材料（BOM）、经过哪些工序（工艺路线）、在哪里做（工作中心），以及它们的历史版本。

## Requirements

### Requirement: FR-MFD-01 工作中心
系统 SHALL 保存工作中心：编号（留空时自动生成，前缀 `WCT`）、名称（必填）、种类、每小时费率（可留空）。种类为“加工”或“等待”；“等待”指不占用机器的过程，如晾干，SHALL NOT 有费率。被工序使用的工作中心 SHALL NOT 能删除，也 SHALL NOT 能改变种类。

#### Scenario: AC-MFD-10 新建工作中心
- **GIVEN** 公司还没有工作中心
- **WHEN** 新建“组装”，费率 90
- **THEN** 编号为 `WCT00001`

#### Scenario: AC-MFD-11 使用中的工作中心
- **GIVEN** 工艺路线 `R00001` 的工序使用“组装”
- **WHEN** 删除“组装”
- **THEN** 被拒绝，并显示 `R00001`

### Requirement: FR-MFD-06 工艺路线
系统 SHALL 为“自制”的产品保存工艺路线：编号（前缀 `R`）、名称、备注，以及 1～100 道按顺序排列的工序。每道工序有：工作中心（必填）、说明（必填，最多 500 字）、准备时间与单件时间（分钟，0 或以上）、每次可做数量（大于 0，默认 1）、固定成本与变动成本（0 或以上）。“等待”种类的工序 SHALL 只有单件时间。一个产品 SHALL 可以有多条工艺路线；产品建立后 SHALL NOT 能更换。

#### Scenario: AC-MFD-12 新建工艺路线
- **GIVEN** 自制的产品“木桌”，工作中心“组装”
- **WHEN** 新建工艺路线，一道工序：准备 30 分钟，单件 2 分钟
- **THEN** 编号为 `R00001`，名称留空时显示“木桌”

#### Scenario: AC-MFD-13 等待的工序
- **GIVEN** 种类为“等待”的工作中心“晾干”
- **WHEN** 工序选择“晾干”并填写准备时间 10
- **THEN** 被拒绝，说明不适用

#### Scenario: AC-MFD-14 调整顺序
- **GIVEN** 工艺路线有工序“切割”“组装”
- **WHEN** 把“组装”移到第一位并保存
- **THEN** 顺序为“组装”“切割”，两道工序的成本不变

### Requirement: FR-MFD-08 BOM
系统 SHALL 为“自制”的产品保存 BOM：编号（前缀 `BO`）、名称、备注、可用的工艺路线（同一产品的，可以多条或没有），以及 1～500 行用料。每行有：物料（必填）、数量（大于 0，最多 4 位小数）、单位（物料的单位或它的换算单位）、备注。一个产品 SHALL 可以有多个 BOM；产品建立后 SHALL NOT 能更换。

#### Scenario: AC-MFD-15 新建 BOM
- **GIVEN** 示例工厂的物料
- **WHEN** 为“木桌”新建 BOM：Table top 1、Table leg 4、Varnish 500 ml（1 l = 1000 ml）
- **THEN** 编号为 `BO00001`，Varnish 行保留为 500 ml

#### Scenario: AC-MFD-16 数量为 0
- **GIVEN** 正在编辑的 BOM
- **WHEN** 一行的数量为 0 并保存
- **THEN** 被拒绝，原因显示在该行的数量处

#### Scenario: AC-MFD-17 其他产品的工艺路线
- **GIVEN** 工艺路线属于“椅子”
- **WHEN** 在“木桌”的 BOM 中选择它
- **THEN** 请求被拒绝，页面的选项中也没有它

### Requirement: FR-MFD-09 不能包含自己
BOM SHALL NOT 直接或通过其他 BOM 包含自己的产品。保存、恢复和替换用料时 SHALL 检查所有未删除的 BOM；拒绝时 SHALL 说明路径。两人同时保存时 SHALL 同样有效。

#### Scenario: AC-MFD-02 循环
- **GIVEN** “木桌”的 BOM 使用 Table leg；Table leg 为自制
- **WHEN** 为 Table leg 新建 BOM，用料为“木桌”
- **THEN** 被拒绝，显示 Table leg → Wooden table → Table leg，没有保存任何内容

#### Scenario: AC-MFD-18 同时保存
- **GIVEN** 甲、乙都是自制，没有 BOM
- **WHEN** 两人同时保存“甲用乙”和“乙用甲”
- **THEN** 只有一个保存成功

### Requirement: FR-MFD-10 多级展开
系统 SHALL 按给定的产品数量，列出 BOM 各级的用料、需要的数量和单位。自制的用料 SHALL 用它的第一个 BOM（按编号，未删除）继续展开，采购的用料不展开。每级的数量 = 上级数量 × 每件数量 × 换算，四舍五入到 4 位小数（BR-MFG-002）。

#### Scenario: AC-MFD-19 三级展开
- **GIVEN** 木桌用 4 个桌腿，桌腿自制，每个用 0.5 kg 木料
- **WHEN** 按 10 张木桌展开
- **THEN** 第 1 级为桌腿 40 pcs，第 2 级为木料 20 kg

#### Scenario: AC-MFD-20 换算单位
- **GIVEN** 木桌每张用 500 ml 清漆，清漆的单位为 l
- **WHEN** 按 10 张展开
- **THEN** 清漆为 5 l

### Requirement: FR-MFD-11 替换用料
系统 SHALL 能把一种用料在选定的 BOM 中换成另一种，并可以给出数量倍数（大于 0，默认 1）。新数量 SHALL 以新物料的单位计：原数量（换算为原物料的单位）× 倍数。任何一个 BOM 会形成循环，或新数量为 0 时，SHALL 全部不修改。

#### Scenario: AC-MFD-06 替换
- **GIVEN** BO00001 使用 Varnish 0.5 l
- **WHEN** 换成 Oil，倍数 2
- **THEN** 该行为 Oil 1 l，BO00001 有一个新版本

#### Scenario: AC-MFD-21 全部或全不
- **GIVEN** 选定两个 BOM，其中一个替换后会形成循环
- **WHEN** 替换
- **THEN** 被拒绝并说明路径，两个 BOM 都不变

### Requirement: FR-MFD-16 版本
每次修改用料、可用工艺路线或工序 SHALL 产生一个新版本，保存当时的全部内容、时间和修改人。版本 SHALL NOT 能修改或删除。系统 SHALL 能查看任一版本，并把它的内容恢复为当前内容；恢复 SHALL 产生新版本。只修改名称或备注 SHALL NOT 产生版本。

#### Scenario: AC-MFD-22 修改产生版本
- **GIVEN** BO00001 为第 1 版，Table leg 为 4
- **WHEN** 改为 5 并保存，再只修改备注并保存
- **THEN** 当前为第 2 版；第 1 版中 Table leg 仍为 4

#### Scenario: AC-MFD-23 恢复旧版本
- **GIVEN** BO00001 有第 1、2 版
- **WHEN** 恢复第 1 版
- **THEN** 内容与第 1 版相同，成为第 3 版

#### Scenario: AC-MFD-24 旧版本用到已删除的物料
- **GIVEN** 第 1 版使用 Varnish；第 2 版不使用，Varnish 已删除
- **WHEN** 恢复第 1 版
- **THEN** 被拒绝，并说明 Varnish 已删除；第 1 版仍可查看，显示 Varnish 的名称

### Requirement: FR-MFD-14 复制
系统 SHALL 能以已有的 BOM 或工艺路线为开始新建一个，可以选择另一个产品。新的 SHALL 有新编号，从第 1 版开始。

#### Scenario: AC-MFD-25 复制给另一个产品
- **GIVEN** “木桌”的 BO00001
- **WHEN** 复制，产品选择“小木桌”并保存
- **THEN** “小木桌”有 BO00002，用料相同，没有工艺路线；BO00001 不变

### Requirement: FR-MFD-17 列表、删除与恢复
BOM 列表 SHALL 显示编号、名称、产品、用料行数；工艺路线列表 SHALL 显示编号、名称、产品、工序数。两者 SHALL 能按编号、名称、产品编号与名称搜索，按编号或名称排序。BOM 列表 SHALL 能按用料筛选，即“用在哪里”。删除后可以恢复；被未删除的 BOM 使用的工艺路线 SHALL NOT 能删除。恢复时如果产品、用料或工艺路线已删除，SHALL 拒绝并说明。

#### Scenario: AC-MFD-26 用在哪里
- **GIVEN** Table leg 用于 BO00001，不用于 BO00002
- **WHEN** 按用料 Table leg 筛选 BOM
- **THEN** 只有 BO00001

#### Scenario: AC-MFD-27 使用中的工艺路线
- **GIVEN** BO00001 使用 R00001
- **WHEN** 删除 R00001
- **THEN** 被拒绝，并显示 BO00001；删除 BO00001 后可以删除

### Requirement: FR-MFD-18 权限与成本
BOM、工艺路线、工作中心 SHALL 分别有查看、新建、修改、删除权限。没有“进价与成本”查看权限的人 SHALL NOT 在页面、接口、版本或日志中得到费率和工序成本；没有修改权限的人 SHALL NOT 能修改它们，但修改工序的其他内容时原有成本 SHALL 保留。

#### Scenario: AC-MFD-28 修改工序不影响成本
- **GIVEN** 工序的固定成本为 5；成员能修改工艺路线，不能查看成本
- **WHEN** 他把单件时间改为 3 并保存
- **THEN** 单件时间为 3，固定成本仍为 5

#### Scenario: AC-MFD-29 日志不显示成本
- **GIVEN** 工作中心的费率从 90 改为 95
- **WHEN** 查看操作日志
- **THEN** 日志显示费率已修改，不显示 90 和 95

#### Scenario: AC-MFD-30 已有的公司
- **GIVEN** 本次更新之前开通的公司
- **WHEN** 更新完成后，预设“工程”角色的成员登录
- **THEN** 可以新建 BOM、工艺路线和工作中心
