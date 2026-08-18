# 当前开发与验证状态

## 已完成

当前开发已完成，核心功能包括：

- `pack`：文件夹 → `.raw` + `.rawinfo`；
- 原始数据按默认 `1 MiB` 分片；
- 每个分片独立 zlib 压缩；
- 每个压缩分片 SHA-256 校验；
- 本地 `.raw` 恢复器；
- HTTP Range 分片下载；
- 下载一个分片后立即解压并写入；
- 分片级重试和指数退避；
- 分片级断点续传；
- 目标磁盘空间预估；
- 路径穿越和分片范围校验；
- `python -m streamable_archive` CLI。

## 本地验证结果

已通过：

```text
25 tests passed
python -m compileall -q streamable_archive
read_lints: no errors
```

测试覆盖：

- 小文件、空文件、Unicode 文件名；
- 1 MiB 边界和余数分片；
- 100 MiB 级分片逻辑；
- 独立压缩块校验与解压；
- 本地恢复；
- HTTP 206 和 Content-Range；
- HTTP Range 请求范围；
- 重试；
- 失败后断点恢复；
- 已完成分片不重复下载；
- 路径穿越；
- 元数据分片范围；
- 磁盘空间不足；
- CLI 帮助和非法参数。

## 通用使用方式

当前推荐使用模块入口：

```bash
python -m streamable_archive pack <source_dir> -o <output_prefix>
python -m streamable_archive fetch <rawinfo_url> -o <target_dir>
```

例如：

```bash
python -m streamable_archive pack <source_dir> -o <output_prefix>
python -m streamable_archive fetch <rawinfo_url> -o <target_dir>
```

如果直接使用 `streamable_archive` 命令时提示找不到命令，请使用 `python -m streamable_archive`，或将 Python 的脚本目录加入当前用户的 `PATH`。

## 手动验收前提

发送端生成的以下两个文件必须放在 HTTP 服务的同一目录，并且 HTTP 服务支持 Range：

```text
project.raw
project.rawinfo
```

在另一台设备上安装 Python 3.12 或更高版本后，将项目目录复制到该设备，执行：

```bash
python3 -m pip install -e .
python3 -m streamable_archive fetch \
  http://<source-host>/share/project.rawinfo \
  -o /data/project
```

建议先确认 HTTP 服务支持 Range：

```bash
curl -i -H "Range: bytes=0-99" \
  http://<source-host>/share/project.raw
```

期望响应包含：

```text
HTTP/1.1 206 Partial Content
Content-Range: bytes 0-99/...
```

## 尚未在其他设备上验证的内容

以下内容需要在其他设备上手动完成：

- 目标设备 Python 环境和依赖安装；
- 目标卷写入；
- 发送端到接收端的真实网络连接；
- 目标文件系统对 Unicode 文件名的实际表现；
- 目标设备磁盘空间报告值；
- 目标设备进程中止后重新执行的实际体验。

本地 HTTP 测试和故障注入已经覆盖了这些流程的逻辑行为，但不能替代真实多设备文件系统和网络验证。

## 当前已知限制

- 第一版不支持符号链接、硬链接和特殊文件；
- 第一版不支持加密和密码；
- 第一版不支持并发下载；
- `.raw` URL 自动由 `.rawinfo` URL 同目录同名推导；
- HTTP 服务必须支持 Range；
- 直接 `streamable_archive` 命令是否可用取决于 Python 脚本目录是否已加入当前用户的 `PATH`；
- 最终解压后的文件仍然必须能放入目标磁盘，边下载边解压只能避免完整压缩包临时副本。
