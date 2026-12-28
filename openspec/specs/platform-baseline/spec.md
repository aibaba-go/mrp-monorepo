# platform-baseline Specification

## Purpose

所有模块共用的基础行为：健康检查、统一错误、配置、模块边界、生成的接口客户端、状态页与语言、后台任务、多实例运行、部署、备份和本地开发。

## Requirements

### Requirement: FR-PLAT-01 健康检查
后端 SHALL 提供两个无需登录的检查：存活检查只说明进程在运行；就绪检查说明数据库可用、可以接收请求，并返回版本标识。数据库不可用时，就绪检查 SHALL 在 5 秒内返回失败。响应 SHALL NOT 包含地址、账号、口令或异常内容。

#### Scenario: AC-PLAT-01 数据库可用
- **GIVEN** 后端已启动，数据库可连接
- **WHEN** 调用就绪检查
- **THEN** 返回 200、数据库状态正常和版本标识

#### Scenario: AC-PLAT-02 数据库不可用
- **GIVEN** 后端已启动，数据库无响应
- **WHEN** 分别调用就绪检查与存活检查
- **THEN** 就绪检查在 5 秒内返回 503，存活检查返回 200
- **AND** 两个响应都不含数据库地址、账号、口令或异常内容

### Requirement: FR-PLAT-02 统一错误响应
所有 4xx 与 5xx 响应 SHALL 使用同一结构，包含错误码、消息键和请求 ID；参数错误 SHALL 列出出错字段。响应 SHALL NOT 包含内部异常内容。同一请求 ID SHALL 出现在服务端日志中。

#### Scenario: AC-PLAT-03 接口不存在
- **WHEN** 调用不存在的接口
- **THEN** 返回 404，正文为统一结构

#### Scenario: AC-PLAT-04 缺少必填参数
- **GIVEN** 某接口要求参数 `q`
- **WHEN** 调用时不提供 `q`
- **THEN** 返回 422，出错字段列表为 `q`

#### Scenario: AC-PLAT-05 内部错误
- **GIVEN** 处理请求时发生未预期的异常
- **WHEN** 客户端收到响应
- **THEN** 返回 500，正文只有通用错误码、消息键与请求 ID
- **AND** 日志中有同一请求 ID 和异常详情

### Requirement: FR-PLAT-03 配置加载
后端 SHALL 只从环境变量读取配置。缺少必需配置时 SHALL 拒绝启动并列出缺少的变量名。凭据 SHALL NOT 有默认值，其值 SHALL NOT 出现在日志、启动错误或响应中。

#### Scenario: AC-PLAT-06 缺少配置
- **GIVEN** 没有提供数据库口令
- **WHEN** 启动后端
- **THEN** 启动失败，错误列出该变量名

#### Scenario: AC-PLAT-07 不输出凭据
- **GIVEN** 数据库口令为一个已知测试值
- **WHEN** 后端启动并处理一次就绪检查
- **THEN** 日志与响应中都没有该值

### Requirement: FR-PLAT-04 模块边界检查
CI SHALL 在后端模块违反 STD-005 规定的依赖方向，或直接引用另一模块除 `service` 以外的内部文件时失败，并指出违规的引用。

#### Scenario: AC-PLAT-08 反向依赖
- **GIVEN** 一处代码让 `core` 引用某个业务模块
- **WHEN** 运行模块边界检查
- **THEN** 检查失败，并指出引用方与被引用方

#### Scenario: AC-PLAT-09 引用内部文件
- **GIVEN** 一处代码让一个模块引用另一模块的数据访问文件
- **WHEN** 运行模块边界检查
- **THEN** 检查失败，并指出引用方与被引用方

### Requirement: FR-PLAT-05 生成的接口客户端
前端 SHALL 只通过由后端生成的客户端调用接口。仓库中的客户端与按当前后端重新生成的结果不一致时，CI SHALL 失败。

#### Scenario: AC-PLAT-10 客户端过期
- **GIVEN** 后端接口已改变，客户端没有重新生成
- **WHEN** CI 运行
- **THEN** CI 失败，并提示重新生成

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

### Requirement: FR-PLAT-07 多实例后台任务
系统 SHALL 允许多个后台进程同时运行。一个任务同一时刻 SHALL 只由一个进程持有。进程中断后，它持有的任务 SHALL 在租约到期后由其他进程接手。同一定时任务的同一计划时间 SHALL 只产生一个任务。任务失败时 SHALL 重试；达到该任务的重试上限后 SHALL 标为最终失败并记录日志。

#### Scenario: AC-PLAT-15 不重复领取
- **GIVEN** 100 个待处理任务和两个后台进程
- **WHEN** 两个进程同时处理
- **THEN** 100 个任务全部完成，每个只执行一次

#### Scenario: AC-PLAT-16 新进程不打断进行中的任务
- **GIVEN** 进程 A 正在执行一个任务，租约有效
- **WHEN** 进程 B 启动
- **THEN** 进程 B 不接手该任务，进程 A 正常完成

#### Scenario: AC-PLAT-17 接手中断的任务
- **GIVEN** 进程 A 领取任务后异常退出，租约为 60 秒
- **WHEN** 租约到期且进程 B 在运行
- **THEN** 进程 B 接手并完成该任务

#### Scenario: AC-PLAT-18 定时任务只产生一次
- **GIVEN** 两个后台进程都在运行，某定时任务计划在 02:00 执行
- **WHEN** 到达 02:00
- **THEN** 只产生一个任务

#### Scenario: AC-PLAT-19 达到重试上限
- **GIVEN** 某任务的重试上限为 3 次，且每次执行都失败
- **WHEN** 首次执行和 3 次重试都结束
- **THEN** 任务标为最终失败，不再执行，日志中有记录

### Requirement: FR-PLAT-08 多实例接口服务
多个后端进程 SHALL 能同时提供服务。进程收到停止信号后 SHALL 不再接收新请求，并在 30 秒内完成已接收的请求。

#### Scenario: AC-PLAT-20 一个实例停止
- **GIVEN** 两个后端实例在同一入口后运行，客户端持续发送请求
- **WHEN** 正常停止其中一个实例
- **THEN** 没有请求因此失败，后续请求由另一实例处理

### Requirement: FR-PLAT-09 部署
推送到 `develop` 且 CI 通过的提交 SHALL 自动部署到测试环境；若它已不是 `develop` 的最新提交，SHALL NOT 自动部署。生产环境 SHALL 只能手动部署 `release` 上 CI 已通过的提交。部署 SHALL 在后端就绪、各前端可访问后才报告成功。凭据 SHALL NOT 进入仓库，数据库 SHALL NOT 能从公网访问。

#### Scenario: AC-PLAT-21 自动部署测试环境
- **GIVEN** 一个提交推送到 `develop`
- **WHEN** 它的 CI 全部通过，且仍是最新提交
- **THEN** 部署到测试环境，生产环境不变

#### Scenario: AC-PLAT-22 CI 未通过
- **GIVEN** 一个提交的 CI 未通过
- **WHEN** 自动或手动触发部署
- **THEN** 不部署

#### Scenario: AC-PLAT-23 分支不符
- **WHEN** 手动选择把 `develop` 部署到生产
- **THEN** 部署被拒绝，不构建镜像

#### Scenario: AC-PLAT-24 部署后不健康
- **GIVEN** 新版本已启动，但连接不到数据库
- **WHEN** 部署流程检查就绪状态
- **THEN** 部署报告失败

#### Scenario: AC-PLAT-25 仓库含有凭据
- **GIVEN** 某提交包含私钥或服务账号密钥
- **WHEN** CI 运行
- **THEN** CI 失败，并指出文件

#### Scenario: AC-PLAT-26 数据库端口
- **GIVEN** 已部署
- **WHEN** 从公网连接服务器的数据库端口
- **THEN** 连接失败

### Requirement: FR-PLAT-10 每日备份
系统 SHALL 每天备份一次数据库，在本机保留 7 天，并复制到阿里云 OSS 的独立存储桶保留 35 天。服务器使用的 OSS 账号 SHALL 只能上传，不能读取或删除备份。复制失败时 SHALL 保留本机备份并报告失败。部署时 SHALL 先备份再迁移；备份失败时 SHALL NOT 迁移。

#### Scenario: AC-PLAT-27 可以恢复
- **GIVEN** 一份每日备份
- **WHEN** 恢复到空数据库
- **THEN** 恢复成功，迁移版本与备份时一致

#### Scenario: AC-PLAT-28 复制失败
- **GIVEN** 备份桶不可写
- **WHEN** 每日备份运行
- **THEN** 本机备份保留，本次运行报告失败

#### Scenario: AC-PLAT-32 服务器不能删除云端备份
- **GIVEN** 云端已有一份备份
- **WHEN** 使用服务器上的 OSS 账号读取或删除它
- **THEN** 两个操作都被拒绝，备份仍在

#### Scenario: AC-PLAT-29 备份失败时不迁移
- **GIVEN** 部署包含数据库迁移，且部署前的备份失败
- **WHEN** 部署运行
- **THEN** 部署停止，数据库结构不变

### Requirement: FR-PLAT-11 本地开发环境
系统 SHALL 提供一条命令，启动本地数据库、后端、一个后台进程和两个前端。安装好 README 所列工具的开发者 SHALL 能在 15 分钟内看到运行中的首页。测试 SHALL 拒绝连接非本机或名称不以 `mrp_test_` 开头的数据库。

#### Scenario: AC-PLAT-30 首次启动
- **GIVEN** 新克隆的仓库，已安装 README 所列工具
- **WHEN** 执行安装与启动命令
- **THEN** 15 分钟内两个前端首页都显示后端状态正常

#### Scenario: AC-PLAT-31 拒绝不安全的测试数据库
- **GIVEN** 测试配置指向远程数据库
- **WHEN** 运行集成测试
- **THEN** 测试在建立连接前失败，并说明原因
