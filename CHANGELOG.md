# Changelog

## [0.3.0] - 2027-01-01

### Added
- 随机匿名 Ed25519 身份：私钥保存在 `secret/signing_key.json`，POSIX 权限为 `0600`
- `anon_crypto.py`：仅用标准库实现 RFC 8032 Ed25519、固定字段签名编码和递归记录 ID
- `anon-leak v2` 签名记录，包含 `id / key / chain / prev / hash / sign`
- 每帖引用上一帖完整签名记录的摘要，修改任何旧记录都会使后续链断开
- `verify --strict` 继续支持规范化正文与原始正文两种检查方式
- 导出目录验证自动忽略 `README.txt`

### Changed
- v2 的 `sign` 是私钥签名；`prev` 是上一帖完整签名记录的摘要，不再使用公开可重算的 `proof` 作为新帖认证
- 验证表改为 `HASH / SIGN / CHAIN`；签名链通过时显示 `signed chain`
- 旧 v1 文本块和旧 JSON 块仍可验证，但显示 `SIGN n/a` 和 `legacy checksum only, no author signature`
- README 明确区分来源连续性与事实真假；预测结果和信誉由公开证据及读者共识判断
- 版本升级为 `0.3.0`，新增模块加入 wheel 和 PyInstaller 自动依赖
- 创建新链不再计算旧的反向哈希链根值，直接显示匿名公钥和链 ID

### Security model
- 第 1 帖建立该链使用的匿名公钥；后续帖必须使用同一公钥和链 ID
- 签名覆盖版本、链 ID、帖号、公钥、前记录 ID、正文哈希和规范化版本
- 记录 ID 覆盖规范签名消息和完整 Ed25519 签名
- 验证器拒绝无效签名、公钥替换、记录 ID 替换、缺帖、混用 v1/v2 和链 ID 变化
- v1 明确标记为未签名兼容格式，不与 v2 构成同一安全等级的链
- 工具仍不判断事实真假；它也继续依赖读者保存和转发链头来发现删尾、分叉和作者双签

### Test report - 2027-01-01

测试环境为 Python 3.12.3。v2 使用随机 Ed25519 身份，因此不同运行产生的公钥和签名不同。

生成帖子结构：

```text
第一帖预测

结果标准：下月公布

  anon-leak v2 · post 1
  id     <完整签名记录的 SHA-256>
  key    <匿名 Ed25519 公钥>
  chain  <随机链 ID>
  prev
  hash   <规范化正文的 SHA-256>
  sign   <Ed25519 签名>
```

第 2 帖的 `prev` 等于第 1 帖的 `id`，公钥和链 ID 保持一致。

验证成功输出：

```text
POST   HASH   SIGN   CHAIN
01     ok     ok     ok
02     ok     ok     ok

verify: pass (2 posts, signed chain, order ok, no tamper)
```

安全与兼容用例结果：

| 输入变化 | 默认结果 | 严格结果 | 说明 |
| --- | --- | --- | --- |
| 原样两帖签名链 | 通过 | 通过 | 签名、内容哈希和记录引用全部通过 |
| 正文末尾多换行 | 通过 | 失败 | 默认规范化，严格只检查原始正文 |
| 行尾增加空格和制表符 | 通过 | 失败 | 默认是明确规定的格式等价 |
| LF 全部改为 CRLF | 通过 | 失败 | 签名绑定规范化版本，严格检测复制变化 |
| 首尾增加空行和空白 | 通过 | 失败 | 默认通过，严格失败 |
| 只改正文内部字符 | 失败 | 失败 | `HASH FAIL`，原签名仍可验证 |
| 同时改正文和显示的内容哈希 | 失败 | 失败 | `SIGN FAIL`，没有私钥不能生成新签名 |
| 替换匿名公钥 | 失败 | 失败 | `SIGN FAIL` |
| 替换显示的记录 ID | 失败 | 失败 | `CHAIN FAIL`，与重新计算的记录 ID 不一致 |
| 删除第 1 帖 | 失败 | 失败 | 帖号不连续且第 2 帖没有可用前记录 |
| 混用 v1 和 v2 | 失败 | 失败 | 未签名格式不能接入签名链 |
| 旧 v1 文本块或 JSON | 通过 | 通过 | 显示 `SIGN n/a` 和 `legacy checksum only` |

最终自动测试实际结果：

```text
PASS_COUNT=20
PASS: RFC 8032 官方向量与篡改拒绝
PASS: 正文规范化规则
PASS: v2 两帖格式、随机私钥权限、身份和完整记录引用
PASS: v2 默认验证与严格验证
PASS: show --payload-only 输出完整签名块
PASS: 尾部换行: 默认通过，严格失败
PASS: 行尾空白: 默认通过，严格失败
PASS: CRLF: 默认通过，严格失败
PASS: 首尾空行: 默认通过，严格失败
PASS: 只改正文: HASH 失败
PASS: 正文和哈希同改: SIGN 失败
PASS: 替换公钥: SIGN 失败
PASS: 替换记录 ID: CHAIN 失败
PASS: 缺少第 1 帖: 链不连续
PASS: v1 文本块和旧 JSON 兼容并标记未签名
PASS: v1 与 v2 混合链被拒绝
PASS: 导出目录忽略 README.txt
PASS: 缺失目录退出码为 2
PASS: 测试输出无 emoji
PASS: chain_post.py 独立初始化、签名和验证
```

发布检查：

```text
PASS: python3 -m py_compile anon_crypto.py anon_leak.py chain_post.py chain_verify.py
PASS: bash scripts/preflight.sh -> preflight: ok
PASS: git diff --check
PASS: 构建 anon_leak-0.3.0-py3-none-any.whl
PASS: 在全新虚拟环境安装 wheel 并完成 create / add / chain-verify
```

### Release cleanup

- 已恢复 POSIX 启动器 `anon_leak`
- 原有 `myleak/` 已归档到仓库外，权限为 `0600`，并从 Git 工作区移除
- 仓库内未保留测试脚本或测试输出文件
- `dist/anon_leak-0.3.0-py3-none-any.whl` 已构建并通过全新环境安装验证

## [0.2.0] - 2026-09-27
### Added
- 四级 banner（无参数 / guide / --version / 首次 create）
- 分级颜色（ok 绿、FAIL 红、warn 黄、next 青、次要暗灰）
- 每条命令末尾 next: 段
- 全局开关 --quiet / --no-banner / --no-color / --verbose
- 方案 B：只存种子 + 按需计算，secret/ 恒定几百字节
### Changed
- 输出全面去 emoji，改 ASCII
- 路径改相对路径
- 退出码规范：成功 0，verify 失败 1，其他错误 2

## [0.1.0] - 2026-09-20
- 初始版本
