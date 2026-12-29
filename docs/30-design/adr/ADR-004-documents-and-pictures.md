---
doc_id: ADR-004
title: "PDF 与图片处理的依赖"
type: adr
status: active
version: 1.0.0
updated: 2026-12-30
doc_source: manual
---

# ADR-004 PDF 与图片处理的依赖

负责人 2026-12-30 确认保留 Pillow；WeasyPrint 此前已选定。

## 背景

报价单需要泰文 PDF（FR-DOC-01），公司资料需要 Logo（FR-SET-01）。用户上传的图片不可信。

## 决定

| 依赖 | 用途 | 理由 |
|---|---|---|
| WeasyPrint | 由 HTML 生成 PDF | 已在 `Project-Baseline.md` §2 选定，DES-003 §3 验证 |
| Pillow | 重新编码上传的图片 | WeasyPrint 本来就依赖它，不增加镜像内容；自己写解析器更不安全 |
| pypdf（仅开发） | 测试中读回 PDF 的文字与金额 | DES-003 §3 要求核对 |
| 系统库 Pango、HarfBuzz，字体 Droid Sans Fallback、DejaVu | WeasyPrint 排版；客户名称中的中日韩等文字 | 只装在后端镜像与 CI |

## 约束

- 图片：只接受 PNG 与 JPEG，最大 2 MB；先限制点数再解码，同时只处理一张；只保存重新编码后的结果，不保存原文件。
- WeasyPrint 加载时会让 Pillow 在整个进程中接受残缺的图片；`core/pictures.py` 读取时关闭这个开关。
- PDF：只允许内嵌资源，每个进程同时最多 2 份。
- 两者都是处理外部输入的库，有安全更新时优先升级。

## 影响

后端镜像从约 470 MB 增加到约 510 MB（同时去掉了安装工具留下的缓存）。Windows 上没有 Pango，`pnpm dev` 不能生成 PDF，须用本机测试环境。
