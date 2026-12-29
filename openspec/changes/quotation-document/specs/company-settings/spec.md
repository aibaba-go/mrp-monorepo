## ADDED Requirements

### Requirement: FR-SET-01 公司资料
每家公司 SHALL 可以填写：泰文与英文的名称（各最多 200 字）、泰文与英文的地址（各最多 500 字，可以多行）、税号与分公司代码、电话、邮箱、网站和 Logo。税号与分公司代码 SHALL 遵守 FR-VEN-02 中泰国的规则。Logo SHALL 为 PNG 或 JPG，最大 2 MB；系统 SHALL 把它缩小到适合打印的大小保存。

#### Scenario: AC-SET-16 填写公司资料
- **GIVEN** 有设置权限的管理员
- **WHEN** 填写两种语言的名称、地址、税号 `0105536000313`、分公司代码 `00000`，上传 Logo 并保存
- **THEN** 之后生成的报价单显示这些内容，分公司显示为“总部”

#### Scenario: AC-SET-17 不是图片的文件
- **GIVEN** 扩展名为 `.png` 的文本文件，或 SVG 文件
- **WHEN** 作为 Logo 上传
- **THEN** 被拒绝，原因显示在 Logo 处，原来的 Logo 不变

#### Scenario: AC-SET-18 税号
- **GIVEN** 公司资料
- **WHEN** 填写税号 `0105536000316`
- **THEN** 被拒绝，原因显示在税号处
