# anon-leak

一个去中心化匿名记录链工具。每个发布者用随机匿名公钥建立身份，从第 1 帖开始连续签署帖子；后续帖子引用上一帖完整签名记录的摘要。读者可以离线验证来源连续性、顺序和内容完整性，再结合公开预测及证据判断其可信程度。

工具不裁决事实真假。预测是否命中、证据是否可信，由读者结合公开结果形成共识。

## 安装

### pip 安装

~~~bash
pip install anon-leak

anon-leak create demo
anon-leak start demo
anon-leak verify demo
~~~

### 下载可执行文件

从 GitHub Releases 下载对应平台的文件：

- anon-leak-windows/anon_leak.exe
- anon-leak-macos/anon_leak
- anon-leak-linux/anon_leak

~~~bash
chmod +x anon_leak
./anon_leak create demo
~~~

### 从源码运行

~~~bash
git clone https://github.com/gmn-cristof/anon-leak.git
cd anon-leak
python3 anon_leak.py create demo
~~~

## 项目目录

~~~text
anon-leak/
├── anon_leak.py       # 一体化 CLI
├── chain_post.py      # 发布和签名
├── chain_verify.py    # 离线验证
├── anon_crypto.py     # Ed25519 和签名记录编码
├── secret/            # 私密种子、签名私钥和发布状态
├── drafts/            # 原始草稿
└── posts/             # 生成的公开帖子
~~~

一体化 CLI 在工作区中为每条链建立独立目录：

~~~text
demo/
├── drafts/
├── posts/
├── secret/
│   ├── chain_secret.json
│   ├── signing_key.json
│   └── chain_state.json
├── export/
├── leak.json
└── .gitignore
~~~

secret/ 包含私密种子、匿名签名私钥和发布状态，绝不能公开。项目默认忽略该目录。

## 快速使用

~~~bash
python3 anon_leak.py create demo -n 3
python3 anon_leak.py start demo
python3 anon_leak.py verify demo
python3 anon_leak.py export demo
~~~

create 会生成随机匿名 Ed25519 身份。也可以指定长度或让程序交互输入种子：

~~~bash
python3 anon_leak.py create demo
python3 anon_leak.py create demo -n 100 -s seed-value
~~~

不建议在命令行传递正式种子，因为 shell 历史可能保存它。

### 发布帖子

~~~bash
python3 anon_leak.py add demo -m "第一篇正文"
python3 anon_leak.py add demo -f 正文.txt
~~~

下一篇会自动使用已发布数量加一作为帖号。所有正文会先按公开规则规范化，然后计算哈希、签名并生成帖子。

生成的第 1 帖包含：

~~~text
正文

  anon-leak v2 · post 1
  id     <完整签名记录的摘要>
  key    <匿名 Ed25519 公钥>
  chain  <随机链 ID>
  prev
  hash   <规范化正文的 SHA-256>
  sign   <Ed25519 签名>
~~~

第 2 帖开始，prev 是上一帖完整签名记录的摘要。签名覆盖版本、链 ID、帖号、公钥、前记录 ID、正文哈希和规范化版本；记录 ID 又覆盖签名，因此任何一层改动都会向后传播。

### 常用命令

| 命令 | 作用 |
| --- | --- |
| anon-leak create <名> [-n 长度] [--random-seed] | 创建匿名身份、种子和链 |
| anon-leak list | 列出链 |
| anon-leak status [名] [--check] | 查看状态，可选验证 |
| anon-leak start [名] | 交互写入并发布 |
| anon-leak add [名] [-f 文件 | -m 文本] | 发布下一篇 |
| anon-leak verify [名] [--strict] | 本地验证 |
| anon-leak show [名] <帖号> [--payload-only] | 查看帖子或签名块 |
| anon-leak export [名] | 导出公开帖子 |
| anon-leak doctor [名] | 检查状态、签名私钥和可验证性 |
| anon-leak guide | 匿名发布检查清单 |

全局选项包括 --quiet、--no-banner、--no-color 和 --verbose。

## 读者验证

~~~bash
python3 chain_verify.py --dir posts/
~~~

成功时：

~~~text
POST   HASH   SIGN   CHAIN
01     ok     ok     ok
02     ok     ok     ok

verify: pass (2 posts, signed chain, order ok, no tamper)
~~~

也可以明确指定文件：

~~~bash
python3 chain_verify.py posts/01.txt posts/02.txt
~~~

导出目录中的 README.txt 会被目录扫描自动跳过：

~~~bash
python3 chain_verify.py --dir export/
~~~

### 严格模式

~~~bash
python3 chain_verify.py --dir posts/ --strict
~~~

默认模式容忍论坛复制造成的换行、行尾空格和空行变化。严格模式只接受提取后的原始正文与签名时保存的规范化正文完全一致。

## 验证保证

v2 验证器检查：

1. 第 1 帖建立一个随机 Ed25519 匿名公钥身份。
2. 后续帖子始终使用同一公钥和同一链 ID。
3. 每帖签名由对应私钥生成。
4. 每帖正文重新计算后等于签名记录中的内容哈希。
5. 第 1 帖没有前帖。
6. 后续帖的 prev 等于上一帖完整签名记录的摘要。
7. 帖号从 1 开始连续。
8. 显示的记录 ID 可以根据规范记录和签名重新计算。

例如攻击者同时修改正文、内容哈希和签名时，没有私钥就无法生成新签名；修改旧帖会改变旧记录 ID，后续帖的 prev 随即断开。

这里的签名证明：

- 内容由该匿名私钥的持有者签署。
- 已经纳入同一条链的旧记录没有被其他密钥改写。
- 帖子的链内顺序和连续性。

签名不证明：

- 爆料在现实中一定真实。
- 发布者的真实姓名或现实身份。
- 作者没有隐瞒后续帖子。
- 作者没有向不同读者展示不同分叉。
- 网络时间或现实发布时间。
- 发布渠道不会删除内容。

预测是否命中由公开判定标准和结果决定；发布者信誉由读者共识形成。读者保存、转发和比较相同链头，可以帮助发现删尾和分叉。

## 正文规范化

默认验证在计算内容哈希前执行：

1. CRLF 和单独的 CR 转为 LF。
2. 去掉每行末尾的空格和制表符。
3. 连续三个及以上的换行压缩为两个。
4. 去掉正文首尾空白。

正文内部字符、内部空格、标点和大小写不会改变。规范化版本写入签名消息，因此未来规则变化不会静默改变旧签名的含义。

## 旧格式兼容

旧版有两种未签名格式：

- anon-leak v1 四行校验块。
- 带 BEGIN / END ANON CHAIN 标记的 JSON 块。

验证器仍可读取它们，但输出会显示：

~~~text
POST   HASH   SIGN   CHAIN
01     ok     n/a    ok

verify: pass (1 posts, legacy checksum only, no author signature)
~~~

旧格式只提供公开校验和，不提供发布者认证，不能和新 v2 签名链视为同一安全等级。

## 私钥和匿名性

- 每把 Ed25519 私钥对应一个可长期使用的匿名发布者身份。
- 所有帖子都由同一公钥产生，因此读者会把它们关联为同一匿名发布者。这是建立连续信誉的必要条件。
- 私钥文件在支持 POSIX 权限的系统上以 0600 创建。
- 应离线备份整个 secret/，不要放入公开仓库或匿名渠道。
- 一旦私钥泄露，攻击者可以继续签署同一匿名身份的新帖。脱机工具无法自动可信地撤销已泄露密钥。
- 工具不联网、不收集遥测；设备、网络和写作方式仍可能暴露真实身份，需要使用者自行采取匿名措施。

## 底层脚本

### 初始化

~~~bash
python3 chain_post.py init
~~~

### 写入草稿

把正文写入 drafts/01.txt、drafts/02.txt 等文件。

### 生成帖子

~~~bash
python3 chain_post.py build --index 1
python3 chain_post.py build --all
~~~

### 读者验证

~~~bash
python3 chain_verify.py --dir posts/
python3 chain_verify.py --dir posts/ --strict
~~~

## 依赖

- Python 3.8 及以上。
- Ed25519 由 cryptography 提供，底层使用 OpenSSL；项目不再自写密码学原语。
- cryptography 通过平台 wheel 分发，不要求用户安装 Python 头文件或编译器。
- PyInstaller 只用于构建单文件可执行发布物，不是运行时依赖。

## 发布检查

~~~bash
bash scripts/preflight.sh
~~~

Windows 可运行：

~~~text
scripts\preflight.cmd
~~~

发布标签 v0.3.0 会触发 GitHub Actions 构建 Linux、macOS 和 Windows 产物。
