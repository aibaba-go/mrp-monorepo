## ADDED Requirements

### Requirement: FR-DOC-11 送货单
系统 SHALL 能把发货单生成为 A4 的 PDF，语言为订单的单据语言，内容为：公司抬头与 Logo、发货单编号、日期、订单编号、客户的采购单号、客户的名称、地址、税号与联系人、送货地址、各行的说明、批次、数量与单位、备注、双方签字处。未发出与已取消的，每页 SHALL 有相应标记。生成 SHALL 需要查看发货单的权限。文件 SHALL NOT 包含价格、成本与物料编号。

#### Scenario: AC-DOC-20 没有价格
- **GIVEN** 英文订单 `CO00001` 的发货单，一行 5 张桌子，批次 `L00001`，单价 70
- **WHEN** 下载 PDF
- **THEN** 标题为 `Delivery note`，有 `CO00001`、`Lot L00001` 与送货地址，没有价格

## MODIFIED Requirements

### Requirement: FR-DOC-07 内容固定
发出报价时，系统 SHALL 保存当时的公司资料、Logo 与客户资料。之后再生成该版本，内容 SHALL 与发出时相同，生成的文件 SHALL 逐字节相同。确认客户订单、下采购单或发货时，系统 SHALL 同样保存双方的资料、负责人与单位的名称；订单之后被修改的，单据 SHALL 显示修改后的行与条款。

#### Scenario: AC-DOC-15 之后改了资料
- **GIVEN** 已发出的版本 1
- **WHEN** 公司改了地址，客户改了名称，客户接受了报价，再下载版本 1
- **THEN** 文件与之前下载的相同
