# data-import Specification

## Purpose

把工厂已有的 Excel 数据一次装入系统，写入前先看清会发生什么，出错的行可以改正后再次导入而不产生重复。

## Requirements

### Requirement: FR-COM-15 导入文件
系统 SHALL 能导入 `.xlsx` 与 CSV 文件，内容为物料、供应商、采购条款、客户、BOM 或库存之一。系统 SHALL 按标题自动对应各列，用户 SHALL 可以修改；必需的列没有对应时 SHALL NOT 能继续。文件 SHALL 最大 5 MB、3000 行、60 列。每个单元格 SHALL 遵守在页面上输入时的同样规则。

#### Scenario: AC-COM-41 自动对应各列
- **GIVEN** 标题为 `Name`、`Group`、`Unit`、`Selling price` 的物料文件
- **WHEN** 选择该文件
- **THEN** 四列都已对应，显示前几行，用户可以改

#### Scenario: AC-COM-42 泰文 CSV
- **GIVEN** 泰国版 Excel 保存的 CSV（Windows-874 编码），名称为 `โต๊ะไม้`
- **WHEN** 选择该文件
- **THEN** 名称正确显示

#### Scenario: AC-COM-43 不能读取的文件
- **GIVEN** 改名为 `.xlsx` 的图片，或只有标题没有内容的文件
- **WHEN** 选择该文件
- **THEN** 被拒绝，并说明原因

#### Scenario: AC-COM-44 数字
- **GIVEN** Excel 中数值单元格 0.1、12 与 1234.5，CSV 中的 `1,234.50`
- **WHEN** 导入为售价
- **THEN** 保存为 0.1、12、1234.5 与 1234.5，没有浮点误差

### Requirement: FR-COM-23 先检查再写入
系统 SHALL 先检查全部行而不写入任何内容，列出将新增、将更新、没有变化与有问题的行数，并对每个问题给出行、列与原因。写入时 SHALL 只写入没有问题的行。检查与写入 SHALL 使用相同的规则。检查时将新增的行 SHALL NOT 更新检查之后由他人建立的记录。

#### Scenario: AC-COM-08 一行有错
- **GIVEN** 5 个物料的文件，第 4 行的售价为 `abc`
- **WHEN** 检查，再写入
- **THEN** 检查指出第 4 行“售价”不是数字；检查后没有新增任何物料；写入后有 4 个物料

#### Scenario: AC-COM-45 写入时才出现的问题
- **GIVEN** 检查没有问题，之后有人用了文件中的一个条码
- **WHEN** 写入
- **THEN** 该行不写入，并说明原因，其余行写入

#### Scenario: AC-COM-46 中途离开
- **GIVEN** 写入到一半时关闭了页面
- **WHEN** 再次打开该导入并继续
- **THEN** 从中断处继续，没有重复的记录

### Requirement: FR-COM-24 新增与更新
编号已存在的行 SHALL 更新该记录，其他行 SHALL 新增；自动编号 SHALL NOT 使用文件中写明的编号。空单元格 SHALL 不改动原值，`-` SHALL 清空该字段。引用的分组、单位、物料与供应商 SHALL 先按编号、再按名称查找；名称对应多条记录时 SHALL 算作问题。勾选“新建缺少的”后，SHALL 建立缺少的分组与单位。文件中同一编号出现两次时，后一行 SHALL 算作问题。

#### Scenario: AC-COM-09 改正后再次导入
- **GIVEN** AC-COM-08 的结果文件，已改正第 4 行
- **WHEN** 再次导入
- **THEN** 新增 1 个，其余没有变化，没有重复

#### Scenario: AC-COM-47 空单元格与减号
- **GIVEN** 物料 `A00001`，售价 70，再订货点 5
- **WHEN** 导入一行：编号 `A00001`，售价为空，再订货点为 `-`
- **THEN** 售价仍为 70，再订货点被清空

#### Scenario: AC-COM-48 缺少的分组
- **GIVEN** 没有分组 `Wood`
- **WHEN** 分别在不勾选和勾选“新建缺少的”时检查
- **THEN** 不勾选时这些行有问题；勾选时没有问题，写入后有一个分组 `Wood`

### Requirement: FR-COM-25 采购条款、客户与 BOM
采购条款 SHALL 以物料、供应商与最小订量确定一条，已有时更新；文件没有最小订量列时以物料与供应商确定，若有多条则拒绝。客户与供应商的行 SHALL 可以带一位联系人，客户还可以带一个开票地址；已有记录的联系人与地址 SHALL 只在没有任何联系人或地址时加入。BOM 的每一行 SHALL 是一个零件，编号相同或（没有编号时）产品相同的行属于同一个 BOM，SHALL 整体替换该 BOM 的零件；其中一行有问题时，整个 BOM SHALL NOT 写入。

#### Scenario: AC-COM-49 导入 BOM
- **GIVEN** 物料“桌子”“桌面”“桌腿”，文件两行：桌子由 1 个桌面和 4 个桌腿组成
- **WHEN** 导入
- **THEN** 桌子有一个 BOM，两个零件；把 4 改为 5 再导入后，是同一个 BOM 的第 2 版

#### Scenario: AC-COM-50 BOM 缺少零件
- **GIVEN** 同一个 BOM 的两行，第二行的零件不存在
- **WHEN** 检查
- **THEN** 指出第二行的零件找不到，该 BOM 整体不写入

#### Scenario: AC-COM-51 采购条款
- **GIVEN** 物料与供应商之间已有价格 10 的条款
- **WHEN** 导入同一物料与供应商、价格 12
- **THEN** 仍只有一条条款，价格为 12

### Requirement: FR-COM-26 结果与模板
检查或写入后，系统 SHALL 提供 Excel 结果文件：原来的各列，加上编号、结果与原因。每种内容 SHALL 有带标题的空白模板。以 `=`、`+`、`-`、`@` 开头的文字 SHALL 作为文字写入文件，不作为公式。导入的单元格 SHALL 在 30 天后删除。

#### Scenario: AC-COM-52 像公式的文字
- **GIVEN** 名称为 `=1+1` 的行
- **WHEN** 下载结果文件并用 Excel 打开
- **THEN** 显示文字 `=1+1`，没有计算

### Requirement: FR-COM-27 导入的权限
导入 SHALL 需要该内容的新建与修改权限；价格与成本列 SHALL 需要相应的权限，没有时算作问题。导入 SHALL 只有建立它的人能够查看。每条新增与修改 SHALL 与手工操作一样记入操作日志。

#### Scenario: AC-COM-53 没有权限
- **GIVEN** 预设“只读”角色的成员
- **WHEN** 打开物料列表，或直接请求导入
- **THEN** 没有“导入”按钮，请求被拒绝

#### Scenario: AC-COM-54 看不到别人的导入
- **GIVEN** Ann 建立的导入
- **WHEN** 同公司的 Bob 或其他公司的人请求它
- **THEN** 找不到
