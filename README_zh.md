# Streamable Archive

Streamable Archive 是一个用 Python 实现的、面向大文件夹跨设备传输的流式分片压缩工具。

它解决的问题是：在发送端压缩一个可能达到几十 GB 的文件夹，然后在接收端通过 HTTP 下载时，不需要先保存完整压缩包，而是能够：

```text
下载一个独立压缩分片
        ↓
校验分片
        ↓
立即解压
        ↓
写入目标文件
        ↓
继续下一个分片
```

因此接收端不需要额外保存完整 `.raw` 压缩文件。目标磁盘仍然必须能够容纳最终解压后的文件。

## 功能

当前版本支持：

- 可运行于支持 Python 的常见操作系统的命令行工具；
- 文件夹流式制作；
- `.raw` + `.rawinfo` 双文件格式；
- 默认按解压后 `1 MiB` 原始数据分片；
- 每个分片独立使用 `zlib` 压缩；
- 每个压缩分片使用 SHA-256 校验；
- 从 `.rawinfo` URL 自动推导同目录下的 `.raw` URL；
- HTTP Range 分片下载；
- 并发下载、并发校验和解压，并使用有界在途窗口控制内存；
- 单分片失败重试和指数退避；
- 分片级断点续传；
- 目标磁盘空间预估；
- 路径穿越和分片范围校验；
- 多文件、空文件、Unicode 文件名和大文件恢复；
- 本地完整单元测试和 HTTP 端到端测试。

当前版本暂不支持：

- GUI；
- 内置 HTTP 文件服务器；
- 网盘或对象存储上传；
- 加密或密码保护；

- 符号链接、硬链接和其他特殊文件；
- 文件权限、所有者等操作系统特有属性的完整还原。

## 工作原理

Streamable Archive 不会先把完整文件压缩成一个连续压缩流再硬切。正确流程是：

```text
原始文件
[原始块 0][原始块 1][原始块 2]...
     ↓         ↓         ↓
独立压缩块 0  独立压缩块 1  独立压缩块 2
     └──────────┬──────────┘
                ↓
            project.raw
```

`.rawinfo` 保存目录结构、文件大小、文件偏移、压缩块偏移、压缩块长度和校验值。

默认的 `1 MiB` 指**解压后的原始数据大小**，不是压缩后的 HTTP 请求大小。由于压缩率不同，每次 Range 请求的实际字节数可能不同。

## 环境要求

- Python `3.12` 或更高版本；
- HTTP 服务端必须支持 `Range` 请求；
- 下载目标磁盘必须能放下最终解压后的全部文件；
- 制作器和下载器不需要额外的运行时依赖。

安装项目：

```bash
python -m pip install -e .
```

安装测试依赖：

```bash
python -m pip install -e ".[test]"
```

如果直接执行 `streamable_archive` 找不到命令，可以使用模块入口：

```bash
python -m streamable_archive --help
```

## 快速开始

### 1. 制作压缩文件

```bash
python -m streamable_archive pack <source_dir> -o <output_prefix>
```

示例：

```bash
python -m streamable_archive pack \
  "/data/project" \
  -o "/share/project"
```


成功后生成：

```text
<output_prefix>.raw
<output_prefix>.rawinfo
```

制作器默认参数：

- 原始分片大小：`1 MiB`；
- 压缩算法：`zlib`；
- 压缩级别：`6`。

自定义分片大小和压缩级别：

```bash
python -m streamable_archive pack \
  "/data/project" \
  -o "/share/project" \
  --chunk-size 4194304 \
  --compression-level 6
```


`--chunk-size` 表示解压后的原始分片大小。更大的分片可以减少 HTTP 请求数量，但一次失败时需要重试的数据更多。

查看制作器帮助：

```bash
python -m streamable_archive pack --help
```

### 2. 通过已有 HTTP 服务暴露文件

Streamable Archive 不内置 HTTP 服务。请使用已有的 HTTP 文件服务器、IIS、Nginx、Python HTTP 服务或其他局域网文件服务，将以下两个文件放在同一目录：

```text
project.raw
project.rawinfo
```

下载器只需要输入 `.rawinfo` URL，例如：

```text
http://192.168.1.10/share/project.rawinfo
```

下载器会自动推导：

```text
http://192.168.1.10/share/project.raw
```

服务端必须支持 HTTP Range。可以使用 curl 检查：

```bash
curl -i \
  -H "Range: bytes=0-99" \
  http://192.168.1.10/share/project.raw
```

期望看到类似响应：

```text
HTTP/1.1 206 Partial Content
Content-Range: bytes 0-99/...
```

如果服务端不支持 Range，下载器不会默认把几十 GB 的 `.raw` 完整下载到本地。

### 3. 下载并边下载边解压

```bash
python -m streamable_archive fetch <rawinfo_url> -o <target_dir>
```

示例：

```bash
python3 -m streamable_archive fetch \
  "http://192.168.1.10/share/project.rawinfo" \
  -o "/data/restored/project"
```


下载器会：

1. 下载并验证 `.rawinfo`；
2. 自动推导 `.raw` URL；
3. 检查元数据和目标磁盘空间；
4. 为每个分片发起 HTTP Range 请求；
5. 校验压缩分片；
6. 解压并写入对应文件偏移；
7. 更新断点进度；
8. 继续下一个分片。

查看下载器帮助：

```bash
python -m streamable_archive fetch --help
```

## 下载器参数

```text
--retries <n>             单个分片最大重试次数，默认 5
--timeout <seconds>       单次 HTTP 请求超时时间，默认 30 秒
--resume                  启用断点续传，默认开启
--no-resume               忽略已有进度并重新开始当前任务
--download-workers <n>    并发下载和解压线程数，默认 4
--max-in-flight <n>       等待单线程落盘的最大分片数，默认是线程数的 2 倍
--sync-every <n>          每写入 n 个分片执行一次 fsync，默认 32
--delete-existing         不询问，直接删除目标目录中的已有内容
```

示例：

```bash
python -m streamable_archive fetch \
  "http://192.168.1.10/share/project.rawinfo" \
  -o "/data/restored/project" \
  --retries 5 \
  --timeout 60 \
  --download-workers 4 \
  --max-in-flight 8 \
  --resume
```

如果目标目录非空，fetch 会询问是否删除其中的全部内容。默认回答 `N`，保留已有内容并继续/断点续传；回答 `Y` 则清空目录后重新开始。脚本场景可以使用 `--delete-existing` 跳过询问并直接清空。


进度文件位置：

```text
<target_dir>/.streamable-archive-progress.json
```

任务完成后，进度文件会自动清理。

## 空间占用说明

边下载边解压只能避免完整 `.raw` 压缩包的临时空间，不能消除最终解压文件所需空间。

例如：

```text
原始文件夹：100 GiB
.raw 压缩文件：60 GiB
最终解压目录：100 GiB
```

下载器至少需要目标磁盘能够容纳最终的 `100 GiB`，并额外容纳当前分片的受控处理缓冲。

开始下载前，下载器会根据 `.rawinfo` 中的 `total_uncompressed_size` 检查可用空间。空间不足时会在首个分片请求之前停止，并输出预计需求和当前可用空间。

## 文件格式

制作器生成两个文件：

```text
<name>.raw
<name>.rawinfo
```

`.raw` 是多个独立压缩块的顺序拼接：

```text
[CompressedChunk0][CompressedChunk1][CompressedChunk2]...
```

`.rawinfo` 是 UTF-8 JSON，主要包含：

- `format` 和 `format_version`；
- `chunk_size`；
- 压缩算法和参数；
- 校验算法；
- 文件和目录清单；
- 原始总大小和压缩总大小；
- 每个分片的 `file_offset`；
- 每个分片的 `raw_offset`；
- 每个分片的 `compressed_size`；
- 每个分片的 `uncompressed_size`；
- 每个分片的 SHA-256。

## 安全行为

下载器会拒绝：

- 绝对路径；
- `..` 路径穿越；
- 文件和目录路径冲突；
- 分片范围重叠或越界；
- 元数据总大小不一致；
- 未通过校验的压缩数据；
- 未完成写入却被标记为完成的数据。

第一版不会执行归档中的程序或脚本，也不会恢复符号链接等特殊文件。

## 测试

运行全部测试：

```bash
python -m pytest -q
```

编译检查：

```bash
python -m compileall -q streamable_archive
```

当前测试覆盖：

- 元数据读写和校验；
- CLI 帮助和非法参数；
- 小文件和边界分片；
- 大文件分片；
- 独立 zlib 压缩块；
- 本地恢复；
- HTTP Range 和 `206 Partial Content`；
- 分片重试；
- 断点续传；
- 已完成分片不重复下载；
- 路径安全；
- 磁盘空间不足；
- HTTP 端到端恢复。

## 已验证的大目录案例

当前版本已完成一个大目录的端到端验证。验证过程包含：制作 `.raw` / `.rawinfo`、通过 HTTP Range 下载、边下载边解压，以及恢复后的逐文件 SHA-256 校验。

验证结果：

```text
源文件：503
子目录：95
原始大小：2,535,408,429 bytes
独立压缩分片：2903
压缩后大小：1,931,778,646 bytes
恢复文件：503
缺失文件：0
多余文件：0
内容不一致：0
```

## 手动验证

在发送端制作完成后，将 `.raw` 和 `.rawinfo` 放在 HTTP 服务同一目录。在另一台设备上安装 Python 3.12 或更高版本，然后执行：

```bash
python3 -m pip install -e .
python3 -m streamable_archive fetch \
  http://<source-host>/share/project.rawinfo \
  -o /data/project
```

也可以使用 `python` 代替 `python3`，具体取决于本机 Python 命令名称。

建议重点验证：

- Python 环境安装；
- 发送端到接收端的网络连接；
- HTTP 服务的 Range 支持；
- 目标磁盘写入；
- Unicode 文件名；
- 中断后重新执行；
- 最终目录与源目录的文件校验。

## 开发文档

- [产品需求文档](docs/PRD.md)
- [实现路线图](docs/ROADMAP.md)
- [开发与验证状态](docs/DEVELOPMENT_STATUS.md)

## 开源许可证

本项目使用 BSD Zero Clause License（0BSD）。0BSD 允许：

- 商业使用；
- 私人使用；
- 修改；
- 复制；
- 分发；
- 再授权。

该许可证不要求保留版权声明或许可证声明。详细内容见 [`LICENSE`](LICENSE)。
