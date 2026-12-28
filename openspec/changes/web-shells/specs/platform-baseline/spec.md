## MODIFIED Requirements

### Requirement: FR-PLAT-06 前端外壳
web-pc 与 web-admin SHALL 各提供一个不需要登录的状态页，显示后端状态与版本；所有页面 SHALL 支持泰文、英文、中文切换。所选语言 SHALL 在同一浏览器中保留。首次访问 SHALL 采用浏览器语言；不属于这三种时采用英文。没有翻译的文字 SHALL 显示英文，并 SHALL 能列出全部缺少的翻译。客户用户登录后的语言按 FR-COM-21。

#### Scenario: AC-PLAT-11 后端正常
- **GIVEN** 就绪检查返回正常
- **WHEN** 没有登录，打开任一应用的状态页
- **THEN** 显示状态正常与版本标识

#### Scenario: AC-PLAT-12 后端不可达
- **GIVEN** 后端无法访问
- **WHEN** 打开任一应用的状态页
- **THEN** 显示明确的失败状态和“重试”操作

#### Scenario: AC-PLAT-13 切换语言
- **GIVEN** 没有登录，登录页为英文
- **WHEN** 切换为泰文并刷新页面
- **THEN** 界面仍为泰文

#### Scenario: AC-PLAT-14 缺少翻译
- **GIVEN** 某条文字只有英文，没有泰文
- **WHEN** 以泰文打开该页面，再运行翻译检查
- **THEN** 该文字显示英文；检查指出缺少的条目
