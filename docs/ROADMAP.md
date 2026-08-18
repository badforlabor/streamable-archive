# Streamable Archive 实现路线图（Roadmap）

- **关联 PRD**：[`docs/PRD.md`](./PRD.md)
- **路线图版本**：v1.0
- **目标**：将 Streamable Archive 从格式原型逐步实现为可在发送端制作、通过 HTTP 暴露、在接收端分片下载并实时解压的 Python 命令行工具。
- **总体策略**：每个里程碑都交付一个可运行、可验证的结果；先验证最容易出错的分片格式，再逐步接入 HTTP、断点续传、空间检查和多设备验收。

---

## 1. 里程碑总览

| 里程碑 | 名称 | 主要结果 | 阶段性验证 |
|---|---|---|---|
| M0 | 工程基线与接口冻结 | Python 项目骨架、CLI 占位、格式契约 | 命令可运行，基础测试通过 |
| M1 | 分片压缩格式原型 | `.raw` + `.rawinfo` 生成和解析 | 小文件、大文件、边界大小可逐字节还原 |
| M2 | 本地恢复器 | 不依赖网络，从本地 `.raw` 按索引恢复目录 | 100 MiB 文件和多文件目录恢复通过 |
| M3 | HTTP Range 下载 | 从 HTTP 按分片请求 `.raw` 并边下边解压 | 服务端请求日志证明未完整下载 `.raw` |
| M4 | 重试与断点续传 | 分片状态、失败重试、进度持久化 | 人为断网/进程中止后可继续，已完成分片不重下 |
| M5 | 空间检查与安全边界 | 磁盘预估、路径校验、覆盖策略 | 空间不足和恶意路径在写入前被阻止 |
| M6 | 多设备端到端 MVP | 发送端制作、HTTP 暴露、接收端下载完整闭环 | 多设备目录校验通过 |
| M7 | 发布准备与质量门禁 | 文档、打包、回归、性能基线 | 清洁环境安装和完整测试通过 |

建议先完成 M0-M2 的本地闭环，再接入网络。这样可以将“格式错误”和“网络错误”分离，降低调试复杂度。

---

## 2. 里程碑 M0：工程基线与接口冻结

### 目标

建立可测试的 Python 项目结构，冻结第一版核心接口和格式约束，但暂不实现完整压缩和下载逻辑。

### 交付物

建议目录结构：

```text
streamable_archive/
  __init__.py
  __main__.py
  cli.py
  constants.py
  errors.py
  models.py
  metadata.py
  packer.py
  downloader.py
  progress.py
  storage.py
  safety.py

tests/
  test_cli.py
  test_metadata.py
  test_models.py

pyproject.toml
README.md
```

核心接口先定义为：

```python
# streamable_archive/models.py
@dataclass(frozen=True)
class ChunkRecord:
    index: int
    file_path: str
    file_offset: int
    uncompressed_size: int
    raw_offset: int
    compressed_size: int
    checksum: str

# streamable_archive/metadata.py
def write_rawinfo(path: Path, metadata: dict) -> None: ...
def read_rawinfo(path: Path) -> dict: ...
def validate_metadata(metadata: dict) -> None: ...

# streamable_archive/packer.py
def pack_directory(
    source_dir: Path,
    output_prefix: Path,
    chunk_size: int = 1024 * 1024,
    compression_level: int = 6,
) -> dict: ...

# streamable_archive/downloader.py
def fetch_archive(
    rawinfo_url: str,
    target_dir: Path,
    retries: int = 5,
    timeout: float = 30.0,
    resume: bool = True,
) -> None: ...
```

### 实现任务

- 创建 `pyproject.toml`，声明 Python 版本下限和测试依赖；
- 创建 `python -m streamable_archive` 入口；
- 实现 `pack` 和 `fetch` CLI 参数解析；
- 定义统一异常类型；
- 定义 `.rawinfo` 的必填字段和版本号 `1`；
- 定义所有大小、偏移量和索引均使用非负整数；
- 明确 `chunk_size` 表示解压后的原始大小；
- 明确校验范围为压缩分片；
- 为 CLI 未实现路径返回非零退出码和清晰提示。

### 阶段性验证

运行：

```bash
python -m streamable_archive --help
python -m streamable_archive pack --help
python -m streamable_archive fetch --help
python -m pytest -q
```

通过标准：

- 三个命令均可启动；
- help 中包含输入、输出和关键参数；
- 非法参数返回非零退出码；
- 元数据模型测试通过；
- 不依赖具体操作系统路径格式。

### 里程碑出口条件

只有 CLI、模型和元数据契约稳定后，才进入 M1。后续任务不得自行修改格式字段含义；若必须变更，需要同步更新 PRD 和路线图。

---

## 3. 里程碑 M1：分片压缩格式原型

### 目标

实现制作器的核心算法：将每个普通文件按原始数据大小切分，每个分片独立使用 zlib 压缩，写入 `.raw` 并生成完整 `.rawinfo`。

### 交付物

- `streamable_archive/packer.py`：流式遍历目录和生成压缩分片；
- `streamable_archive/metadata.py`：元数据生成、规范化和 SHA-256；
- `streamable_archive/models.py`：文件、目录、分片模型；
- `tests/test_packer.py`；
- `tests/test_metadata.py`；
- CLI `pack` 可用。

### 核心实现规则

1. 读取文件时最多保留当前原始分片；
2. 每个分片创建独立 zlib 压缩上下文；
3. 压缩后的字节直接追加到 `.raw`；
4. `raw_offset` 使用写入前的 `.raw` 文件位置；
5. `compressed_size` 使用实际写入长度；
6. `file_offset` 使用分片在源文件中的原始偏移；
7. 每个分片计算 SHA-256；
8. 最后一个分片可以小于 `chunk_size`；
9. 空文件必须出现在文件清单中，但不生成压缩分片；
10. `.rawinfo` 写入临时文件，完成后原子重命名；
11. 制作失败时不得发布看起来完整的 `.rawinfo`。

### 必须覆盖的测试

- 小于 `1 MiB` 的文件；
- 恰好 `1 MiB` 的文件；
- `1 MiB + 1` 字节的文件；
- `100 MiB` 文件；
- 高压缩率文本；
- 已压缩或随机内容；
- 多层目录和 Unicode 文件名；
- 空文件和空目录；
- 每个 `ChunkRecord` 的偏移、长度和校验值一致；
- 读取 `.raw` 对应范围后可以独立 zlib 解压。

### 阶段性验证

创建临时目录并运行：

```bash
python -m streamable_archive pack ./fixtures/source -o ./artifacts/sample
python -m pytest tests/test_packer.py tests/test_metadata.py -q
```

验证脚本必须逐个分片执行：

1. 从 `.raw` 读取 `[raw_offset, raw_offset + compressed_size)`；
2. 校验 SHA-256；
3. 独立解压；
4. 与源文件对应的 `[file_offset, file_offset + uncompressed_size)` 比较。

通过标准：

- 所有分片可独立解压；
- `.rawinfo` 中的分片范围不重叠、不越界且连续；
- 100 MiB 文件不会作为单个 100 MiB 压缩流写入；
- 制作器内存占用不随文件总大小线性增长；
- 源文件内容不被修改。

### 里程碑出口条件

M1 完成后，格式才具备实现下载器的条件。任何格式级 bug 必须在此阶段修复，不推迟到 HTTP 阶段。

---

## 4. 里程碑 M2：本地恢复器

### 目标

先不接网络，实现一个从本地 `.raw` 和 `.rawinfo` 恢复目录的核心解压器，用于验证文件偏移写入、目录创建和大文件恢复。

### 交付物

建议新增：

```text
streamable_archive/restorer.py
tests/test_restorer.py
```

核心接口：

```python
def restore_from_local(
    raw_path: Path,
    rawinfo_path: Path,
    target_dir: Path,
) -> None: ...
```

### 实现任务

- 读取并验证 `.rawinfo`；
- 创建目录；
- 按 `file_path` 创建普通文件；
- 按 `file_offset` 定位写入；
- 校验每个压缩分片后再写入；
- 校验解压后的长度；
- 对大文件预分配或安全扩展到声明大小；
- 完成后对文件执行逐字节校验；
- 不执行任何归档内容；
- 暂不处理符号链接、硬链接和特殊文件。

### 阶段性验证

运行：

```bash
python -m streamable_archive pack ./fixtures/source -o ./artifacts/sample
python -m streamable_archive restore ./artifacts/sample.rawinfo ./artifacts/sample.raw -o ./artifacts/restored
python -m pytest tests/test_restorer.py -q
```

如果第一版 CLI 不暴露 `restore`，则由测试直接调用 `restore_from_local`。

必须验证：

- 多文件目录结构完全一致；
- 100 MiB 文件逐字节一致；
- 分片乱序恢复仍能正确写入文件偏移；
- 损坏压缩分片不会写入目标文件；
- 恢复结果与制作前的文件清单一致。

### 里程碑出口条件

本地恢复器通过后，格式、压缩和写入偏移已经形成闭环。M3 只替换数据来源，不改变解压语义。

---

## 5. 里程碑 M3：HTTP Range 下载与边下载边解压

### 目标

将本地恢复器的压缩分片来源替换为 HTTP Range 请求，实现真正的“下载一个压缩分片，校验，解压并写入”。

### 交付物

建议新增：

```text
streamable_archive/http_client.py
streamable_archive/url.py
tests/test_http_client.py
tests/test_downloader.py
```

核心接口：

```python
def derive_raw_url(rawinfo_url: str) -> str: ...

def fetch_range(
    url: str,
    start: int,
    length: int,
    timeout: float,
) -> bytes: ...

def fetch_archive(
    rawinfo_url: str,
    target_dir: Path,
    retries: int = 5,
    timeout: float = 30.0,
    resume: bool = True,
) -> None: ...
```

### 实现任务

- 下载 `.rawinfo`；
- 验证 URL 为 HTTP/HTTPS；
- 将 `.rawinfo` 后缀替换为 `.raw`；
- 发起 `Range: bytes=start-end`；
- 要求响应为 `206 Partial Content`；
- 校验 `Content-Range`、响应长度和分片校验值；
- 将当前分片交给本地恢复逻辑；
- 当前分片完成后立即释放缓冲；
- 不创建完整 `.raw` 本地副本；
- 对不支持 Range 的服务端返回明确错误。

### 测试服务

测试中应使用本地 HTTP 服务，服务端必须记录：

- 请求 URL；
- `Range` 请求头；
- 返回状态码；
- 返回字节范围。

测试至少包括：

- 正常 `206` 响应；
- Range 起止位置错误；
- 响应体长度错误；
- HTTP 416；
- HTTP 404；
- 服务端不支持 Range；
- URL 包含查询参数；
- `.rawinfo` 与 `.raw` 不在预期位置。

### 阶段性验证

运行：

```bash
python -m streamable_archive pack ./fixtures/source -o ./artifacts/sample
python -m pytest tests/test_http_client.py tests/test_downloader.py -q
```

端到端验证必须证明：

- 第一个分片请求完成后，目标文件已经出现对应内容；
- 服务端未收到“下载整个 `.raw`”的请求；
- 请求范围与 `.rawinfo` 中的 `raw_offset` 和 `compressed_size` 完全一致；
- 下载器内存中只保留当前分片和受控缓冲。

### 里程碑出口条件

M3 完成后，已经具备 PRD 的核心用户价值：不下载完整压缩文件即可开始解压。

---

## 6. 里程碑 M4：重试与断点续传

### 目标

让下载器能应对局域网抖动、连接中断、进程退出和分片校验失败。

### 交付物

建议新增：

```text
streamable_archive/progress.py
streamable_archive/retry.py
tests/test_progress.py
tests/test_retry.py
```

核心接口：

```python
@dataclass
class ProgressState:
    rawinfo_url: str
    raw_url: str
    metadata_checksum: str
    format_version: int
    target_dir: str
    chunk_states: dict[int, str]


def load_progress(path: Path) -> ProgressState | None: ...
def save_progress(path: Path, state: ProgressState) -> None: ...
def retry_with_backoff(operation, retries: int, base_delay: float): ...
```

### 实现任务

- 分片状态支持 `pending`、`downloading`、`verified`、`extracted`；
- 只有写入成功且进度文件持久化成功后才标记 `extracted`；
- 进度文件采用临时文件加原子替换；
- 任务启动时校验 URL、格式版本、目标目录和 metadata checksum；
- 已完成分片不再发起 HTTP 请求；
- 网络错误、5xx、响应长度错误、Range 错误和校验失败支持指数退避；
- 404、403、非法元数据和空间不足不做无意义重试；
- 进程被终止后重新启动可恢复；
- `--fresh` 清除当前任务进度并重新开始；
- 失败时保留已完成文件和进度状态。

### 故障注入测试

使用测试 HTTP 服务按请求次数注入故障：

1. 第一次请求断开连接，第二次成功；
2. 前两次返回 500，第三次成功；
3. 返回错误分片内容，触发校验重试；
4. 下载到一半强制终止进程；
5. 恢复后统计已完成分片的请求次数必须为 0；
6. 进度文件损坏；
7. 使用不同 URL 或不同 `.rawinfo` 复用旧进度。

### 阶段性验证

运行：

```bash
python -m pytest tests/test_progress.py tests/test_retry.py tests/test_downloader.py -q
```

验收标准：

- 故障分片最终可以恢复；
- 超过最大重试次数后返回明确错误；
- 中断重启后只处理未完成分片；
- 已完成分片不会重复下载或重复写入；
- 进度文件损坏不会导致静默错误恢复。

### 里程碑出口条件

M4 完成后，下载器具备可用的网络可靠性和断点续传能力。

---

## 7. 里程碑 M5：磁盘空间检查与安全边界

### 目标

在实际写入前发现不可执行的任务，并防止恶意或异常 `.rawinfo` 导致路径穿越、越界读取和错误覆盖。

### 交付物

建议新增：

```text
streamable_archive/safety.py
streamable_archive/disk.py
tests/test_safety.py
tests/test_disk.py
```

核心接口：

```python
def validate_relative_path(path: str) -> str: ...
def validate_chunk_ranges(metadata: dict, raw_size: int | None) -> None: ...
def estimate_required_space(metadata: dict, target_dir: Path) -> int: ...
def check_disk_space(target_dir: Path, required_bytes: int) -> None: ...
```

### 实现任务

- 拒绝绝对路径；
- 拒绝 `..` 穿越；
- 统一路径分隔符；
- 检查重复路径和文件/目录冲突；
- 检查 `raw_offset + compressed_size` 不溢出且不越界；
- 检查文件分片覆盖范围完整且不重叠；
- 校验总文件大小、总压缩大小与分片汇总一致；
- 读取目标卷可用空间；
- 估算最终输出空间、当前分片缓冲和安全余量；
- 默认不覆盖已存在的目标文件，明确策略后才允许覆盖；
- 磁盘不足时在第一个分片下载前停止。

### 阶段性验证

运行：

```bash
python -m pytest tests/test_safety.py tests/test_disk.py -q
```

必须验证：

- 恶意路径不会在目标目录外创建文件；
- 伪造偏移不会读取 `.raw` 之外的数据；
- 元数据总量不一致会在下载前失败；
- 空间不足会输出预计需求、可用空间和差值；
- 下载过程中目标文件已存在时行为符合预期；
- 空间检查失败不会产生新的分片请求。

### 里程碑出口条件

M5 完成后，才允许进入真实多设备测试。此阶段重点是避免“数据能解压但写错路径”或“传输开始后才发现明显空间不足”。

---

## 8. 里程碑 M6：多设备端到端 MVP

### 目标

在不同设备之间验证完整用户流程，形成第一版可用 MVP。

### 交付物

- 发送端可运行的制作器；
- 接收端可运行的下载器；
- README 使用说明；
- HTTP Range 服务端要求说明；
- 端到端测试脚本；
- 最小示例数据集。

### 端到端流程

1. 在发送端生成包含以下内容的测试目录：
   - 多层目录；
   - Unicode 文件名；
   - 空文件；
   - 小于 1 MiB 的文件；
   - 100 MiB 文件；
   - 已压缩文件；
2. 发送端执行 `pack`；
3. 使用支持 HTTP Range 的现有服务暴露 `.raw` 和 `.rawinfo`；
4. 接收端执行 `fetch`；
5. 中途断网一次；
6. 下载进程中止并重新执行一次；
7. 比较源目录与目标目录的路径、大小和 SHA-256；
8. 确认接收端没有保存完整 `.raw` 临时副本。

### 阶段性验证

发送端：

```bash
python -m streamable_archive pack ./test-data -o ./share/test-data
```

接收端：

```bash
python -m streamable_archive fetch http://<host>/test-data.rawinfo -o ./restored/test-data
```

验收标准：

- 发送端制作成功；
- 接收端可以从 `.rawinfo` URL 自动推导 `.raw` URL；
- 目标目录逐字节还原；
- 断网恢复成功；
- 进程重启后不重复下载完成分片；
- 空间提示准确且可理解；
- 不依赖发送端或接收端的特定路径语义；
- Python 版本和依赖在两端均可安装。

### 里程碑出口条件

M6 完成后，Streamable Archive 达到 PRD 中 MVP 的核心验收标准，可以供目标用户试用。

---

## 9. 里程碑 M7：发布准备与质量门禁

### 目标

将原型整理为可重复安装、可回归测试和可交付的 Python 工具。

### 交付物

- 完整 `README.md`；
- 安装说明；
- 安装示例；
- HTTP 服务端配置说明；
- CHANGELOG；
- 版本号；
- 测试报告；
- 性能基线报告；
- 可选的 wheel 或源码发布包。

### 质量任务

- 执行完整单元测试和端到端测试；
- 执行格式兼容性测试；
- 执行 Unicode、空文件、边界分片和超大文件测试；
- 检查日志是否泄露 URL 查询参数；
- 检查所有异常是否返回非零退出码；
- 检查中断后临时文件和进度文件清理策略；
- 检查清洁虚拟环境安装；
- 检查不同操作系统的路径兼容性；
- 测量制作器和下载器峰值内存；
- 测量局域网下的分片请求和恢复速度。

### 发布门禁

以下命令必须通过：

```bash
python -m pytest -q
python -m compileall streamable_archive
python -m streamable_archive --help
```

发布前必须确认：

- PRD 与实际格式实现一致；
- `.rawinfo` 版本和校验规则有文档说明；
- 不支持的能力已明确列出；
- 用户知道服务端必须支持 HTTP Range；
- 用户知道目标磁盘仍需容纳最终解压内容；
- 用户知道下载器不会自动提供 HTTP 服务；
- 至少完成一次发送端 → HTTP → 接收端的真实验证。

---

## 10. 阶段性验证矩阵

| 能力 | 首次验证里程碑 | 最终验证里程碑 | 验证方式 |
|---|---|---|---|
| CLI 可运行 | M0 | M7 | help、错误码、命令行测试 |
| `.rawinfo` 结构 | M0 | M7 | JSON schema/字段校验 |
| 独立压缩分片 | M1 | M6 | 每块独立解压并逐字节比较 |
| 大文件分片 | M1 | M6 | 100 MiB 和几十 GB 测试 |
| 本地恢复 | M2 | M6 | 本地 `.raw` 恢复目录 |
| HTTP Range | M3 | M6 | 服务端请求日志和 Content-Range 校验 |
| 边下载边解压 | M3 | M6 | 首个 Range 完成后检查目标文件内容 |
| 重试 | M4 | M6 | 故障注入和指数退避测试 |
| 断点续传 | M4 | M6 | 中断后请求计数和进度文件验证 |
| 磁盘检查 | M5 | M6 | 模拟可用空间不足 |
| 路径安全 | M5 | M7 | 路径穿越和冲突元数据 |
| 多设备闭环 | M6 | M7 | 发送端制作、接收端下载 |
| 可交付性 | M7 | M7 | 清洁环境安装和回归测试 |

---

## 11. 建议的提交节奏

每个里程碑内部按以下节奏提交，保证问题容易定位：

1. 先提交测试和接口契约；
2. 再提交最小实现；
3. 通过单元测试后提交边界处理；
4. 通过阶段性验证后再进入下一里程碑；
5. 每个里程碑完成后单独提交一个可回滚节点。

建议提交信息：

```text
chore: bootstrap streamable_archive project
feat: add independent compressed chunk format
feat: restore files from local raw archive
feat: download chunks with http range
feat: add retry and resumable progress
feat: validate paths and disk space
test: verify cross-platform end-to-end flow
docs: add usage and release documentation
```

---

## 12. 风险与应对

| 风险 | 影响 | 应对策略 |
|---|---|---|
| HTTP 服务不支持 Range | 无法按分片下载 | M3 早期检测并明确失败，不自动完整下载 |
| `.raw` 被远端替换 | 偏移和校验全部失效 | `.rawinfo` 元数据校验、分片 SHA-256、总长度检查 |
| 大量小文件导致索引变大 | `.rawinfo` 体积和解析时间上升 | M1 统计实际规模，后续考虑二进制索引 |
| 分片太小导致请求次数多 | 网络效率下降 | `chunk_size` 可配置，M6 进行 1/4/16 MiB 对比 |
| 分片太大导致重试成本高 | 单次失败损失增加 | 默认 1 MiB，后续根据实测调整 |
| 目标目录空间在运行中被占用 | 中途写入失败 | 开始前预估、运行中检测、失败后保留进度 |
| 不同操作系统的路径差异 | 恢复路径错误 | 统一使用规范化相对路径并做安全校验 |
| 进程中止造成进度与文件不同步 | 跳过未完整写入分片 | 先完成写入和 flush，再原子更新进度 |
| 源目录制作期间发生变化 | 产物不一致 | MVP 记录文件元数据，制作前后可选 verify；后续增加变更检测 |
| zlib 压缩性能不足 | 制作时间过长 | 先以标准库实现正确性，后续评估 zstandard |

---

## 13. MVP 完成定义（Definition of Done）

只有同时满足以下条件，才认为 MVP 完成：

- [ ] 发送端 `pack` 能将普通文件夹生成 `.raw` 和 `.rawinfo`；
- [ ] 每个原始分片独立压缩、独立校验、独立解压；
- [ ] 单个 100 MiB 文件按约 1 MiB 原始分片处理；
- [ ] 接收端 `fetch` 只需要 `.rawinfo` URL；
- [ ] 下载器使用 HTTP Range 获取分片；
- [ ] 下载一个分片后即可校验、解压并写入；
- [ ] 下载器不保存完整 `.raw` 本地副本；
- [ ] 网络波动时当前分片可重试；
- [ ] 进程中止后可继续，完成分片不重复下载；
- [ ] 目标磁盘不足时能提前提示或阻止；
- [ ] 路径穿越和非法元数据会被拒绝；
- [ ] 源目录与目标目录逐字节一致；
- [ ] 发送端 → HTTP → 接收端真实闭环测试通过；
- [ ] README 能让新用户独立完成一次制作和下载。

---

## 14. 下一步

建议从 **M0：工程基线与接口冻结** 开始，不立即实现复杂的 HTTP 逻辑。第一轮开发顺序为：

1. 建立项目结构和测试入口；
2. 固化 `.rawinfo` 字段与校验规则；
3. 用小文件和 100 MiB 文件验证独立分片格式；
4. 实现本地恢复器；
5. 本地闭环通过后再接入 HTTP Range。
