# platform-admin Specification

## Purpose

TBD - created by archiving change identity-and-members. Update Purpose after archive.

## Requirements

### Requirement: FR-ADM-01 平台运营账号
平台运营人员 SHALL 使用与客户账号分开的账号，以用户名和口令登录，用户名不区分大小写。账号 SHALL 只能在服务器上用命令新建、停用和重设口令。口令 SHALL 至少 12 个字符，其余按 BR-IAM-001；登录失败按 BR-IAM-002 限制。会话 SHALL 在 30 分钟没有操作或登录满 12 小时后结束。

#### Scenario: AC-ADM-01 用命令建立账号后登录
- **GIVEN** 服务器管理员用命令建立账号 `Ops`
- **WHEN** 用 `ops` 和正确的口令登录平台后台
- **THEN** 登录成功；口令没有出现在命令参数、日志或数据库中

#### Scenario: AC-ADM-02 停用账号
- **GIVEN** 一名已登录的运营人员
- **WHEN** 在服务器上用命令停用该账号
- **THEN** 下一个请求被拒绝，也不能再登录

#### Scenario: AC-ADM-03 两种账号互不通用
- **GIVEN** 一个客户会话和一个运营会话
- **WHEN** 用客户会话调用平台后台接口，用运营会话调用客户接口
- **THEN** 两次都被拒绝，要求登录

#### Scenario: AC-ADM-04 运营会话到期
- **GIVEN** 一个运营会话，最后一次操作在 31 分钟前
- **WHEN** 发送请求
- **THEN** 被拒绝，要求登录

### Requirement: FR-ADM-02 开通公司
运营人员 SHALL 能新建公司，填写公司名称（1～100 个字符）和首位管理员的邮箱。公司、预设角色与管理员邀请 SHALL 一起建立，或都不建立。运营人员 SHALL 能查看公司列表与状态，在首位管理员加入之前 SHALL 能重新生成邀请。

#### Scenario: AC-ADM-05 开通后管理员加入
- **GIVEN** 运营人员新建公司“测试公司”，管理员邮箱为 `ann@example.com`
- **WHEN** 对方用邀请链接设置姓名和口令
- **THEN** 对方已登录，是该公司的管理员，能邀请其他成员

#### Scenario: AC-ADM-06 中途出错
- **GIVEN** 新建公司的过程中，建立邀请时出错
- **WHEN** 查看公司列表
- **THEN** 没有这家公司，也没有它的角色

#### Scenario: AC-ADM-07 首位管理员的链接过期
- **GIVEN** 首位管理员没有在 7 天内接受邀请
- **WHEN** 运营人员重新生成邀请，对方打开新链接
- **THEN** 对方能加入并成为管理员；已有管理员的公司不能再这样生成

### Requirement: FR-ADM-03 停用与恢复公司
运营人员 SHALL 能停用和恢复公司。停用后成员 SHALL 立即不能进入该公司，数据 SHALL 完整保留；恢复后 SHALL 一切照旧。

#### Scenario: AC-ADM-08 停用后恢复
- **GIVEN** 公司 A 有已登录的成员
- **WHEN** 运营人员停用 A，之后恢复
- **THEN** 停用期间成员的请求被拒绝；恢复后可以继续使用，成员与角色不变

### Requirement: FR-ADM-04 帮助用户重设口令
运营人员 SHALL 能按邮箱为客户用户生成重设口令的链接（BR-IAM-007），交给本人使用。公司管理员 SHALL NOT 有此功能，因为同一账号可能还属于其他公司。

#### Scenario: AC-ADM-09 生成重设链接
- **GIVEN** 没有发信服务，用户 `ann@example.com` 忘记口令
- **WHEN** 运营人员为该邮箱生成链接，用户用它设置新口令
- **THEN** 用户能用新口令登录，原有会话全部结束，链接不能再次使用

#### Scenario: AC-ADM-10 公司管理员不能生成
- **GIVEN** 公司 A 的管理员
- **WHEN** 尝试为本公司成员生成重设链接
- **THEN** 没有这样的接口可用，请求被拒绝

### Requirement: FR-ADM-05 访问客户数据须先有记录
在记录访问与修改的功能完成之前，运营会话 SHALL NOT 能读取或修改客户的业务数据、成员和角色。运营人员 SHALL 只能看到公司的名称、状态、开通时间，以及首位管理员是否已加入。

#### Scenario: AC-ADM-11 目前不开放
- **GIVEN** 已登录的运营人员，和一家有成员的公司
- **WHEN** 指明该公司，读取它的成员与角色
- **THEN** 被拒绝；公司列表中没有成员的姓名或邮箱
