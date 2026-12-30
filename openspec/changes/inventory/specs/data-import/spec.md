# data-import

## MODIFIED Requirements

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
