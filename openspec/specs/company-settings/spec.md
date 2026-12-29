# company-settings Specification

## Purpose

一家公司自己的默认值，例如税率与报价有效期。新单据按这些值开始，已有的单据不受之后修改的影响，所以改动设置不会改变已经发给客户的内容。

## Requirements

### Requirement: FR-SET-13 销售默认值
每家公司 SHALL 有默认税率（0～100，最多 2 位小数，初始 7%）和报价有效天数（1～365，初始 30）。查看与修改 SHALL 分别需要设置的相应权限；修改 SHALL 记入操作日志，且 SHALL NOT 影响已有的单据。

#### Scenario: AC-SET-15 修改税率
- **GIVEN** 默认税率 7%，已有一份税率 7% 的报价
- **WHEN** 管理员把默认税率改为 10%，再为泰国客户建立报价
- **THEN** 新报价的税率为 10%，已有的仍为 7%
