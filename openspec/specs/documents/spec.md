# documents Specification

## Purpose

由业务记录生成可以发给客户的文件，使用公司自己的抬头和客户的语言。同一条记录的同一版本，无论何时生成，内容都相同。

## Requirements

### Requirement: FR-DOC-01 PDF 报价单
系统 SHALL 能把报价的任一版本生成为 A4 的 PDF，语言为该版本的单据语言，内容为：公司抬头与 Logo、报价编号与版本、日期、有效期、客户的名称、地址、税号与联系人、各行的说明、数量、单位、单价、折扣与金额、合计、折扣、税额与总额、付款期限、交期、备注、负责人、双方签字处。表格跨页时，每页 SHALL 有表头和页码。文字 SHALL 可以选取。生成 SHALL 需要查看报价的权限。文件 SHALL NOT 包含成本与毛利率。

#### Scenario: AC-DOC-10 英文报价单
- **GIVEN** 已发出的英文报价 `QT00001` 版本 1，一行 2 个、单价 50.00，折扣 10%，税率 20%
- **WHEN** 下载 PDF
- **THEN** 有 `Quotation`、`QT00001`、客户名称、折扣 10.00、税额 18.00、总额 108.00 THB，日期形如 `29 December 2026`

#### Scenario: AC-DOC-11 泰文报价单
- **GIVEN** 同一内容的泰文报价
- **WHEN** 下载 PDF
- **THEN** 标题为 `ใบเสนอราคา`，日期形如 `29 ธันวาคม 2569`，泰文元音与声调位置正确，数字可以读回

#### Scenario: AC-DOC-12 很多行
- **GIVEN** 有 60 行的报价
- **WHEN** 下载 PDF
- **THEN** 有两页或更多，每页都有表头与页码，合计部分不被拆到两页

#### Scenario: AC-DOC-13 多档数量
- **GIVEN** 一行有 100 和 200 两档
- **WHEN** 下载 PDF
- **THEN** 两档各有单价与金额，没有总额，并注明请选择数量及税率

#### Scenario: AC-DOC-14 草稿
- **GIVEN** 草稿版本
- **WHEN** 下载 PDF
- **THEN** 每页有“草稿”标记

### Requirement: FR-DOC-07 内容固定
发出报价时，系统 SHALL 保存当时的公司资料、Logo 与客户资料。之后再生成该版本，内容 SHALL 与发出时相同，生成的文件 SHALL 逐字节相同。

#### Scenario: AC-DOC-15 之后改了资料
- **GIVEN** 已发出的版本 1
- **WHEN** 公司改了地址，客户改了名称，客户接受了报价，再下载版本 1
- **THEN** 文件与之前下载的相同

### Requirement: FR-DOC-08 只使用自己的内容
生成文件时，系统 SHALL NOT 读取网络或服务器上的其他文件；记录中的文字 SHALL 原样显示，不作为格式解释。

#### Scenario: AC-DOC-16 像代码的文字
- **GIVEN** 说明为 `<img src="http://example.com/x.png"><b>Table</b>` 的报价行
- **WHEN** 下载 PDF
- **THEN** 该文字原样显示，没有发出网络请求
