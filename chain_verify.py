#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""anon-leak 读者端脚本。

读者只凭公开的帖子内容，即可验证：
    1. 所有帖子来自同一条哈希链（同源）；
    2. 帖子顺序正确；
    3. 正文未被篡改；
    4. 攻击者无法伪造后续帖子。

用法：
    python chain_verify.py file1.txt file2.txt ...   # 按指定文件验证
    python chain_verify.py --dir posts/              # 验证目录下所有 .txt 帖子
"""

import argparse
import hashlib
import json
import os
import re
import sys

import anon_crypto

# ---------------------------------------------------------------------------
# 常量
# ---------------------------------------------------------------------------
VERSION = "0.3.1"
SCHEME = "anon-hash-chain-v1"
HASH_NAME = "sha256"
BEGIN_MARK = "-----BEGIN ANON CHAIN-----"
END_MARK = "-----END ANON CHAIN-----"


# ---------------------------------------------------------------------------
# 输出层（只改展示，不改变任何验证逻辑）
# ---------------------------------------------------------------------------
GREEN = "32"
RED = "31"
YELLOW = "33"
DIM = "2"
RESET = "0"

COLOR_ENABLED = True
VERBOSE = False
QUIET = False


def color(s, code):
    """仅在 TTY 且未禁用颜色时输出 ANSI 颜色；否则原样返回。"""
    if not COLOR_ENABLED or not sys.stdout.isatty():
        return s
    return f"\x1b[{code}m{s}\x1b[0m"


def set_output(verbose=False, quiet=False, color_enabled=True):
    """设置输出层全局开关（由 main 调用）。"""
    global VERBOSE, QUIET, COLOR_ENABLED
    VERBOSE = verbose
    QUIET = quiet
    COLOR_ENABLED = color_enabled


# ---------------------------------------------------------------------------
# 基础工具
# ---------------------------------------------------------------------------
def sha256_hex(data):
    """计算字节数据的 SHA-256 十六进制摘要。"""
    return hashlib.sha256(data).hexdigest()


def sha256_text(text):
    """计算字符串（按 UTF-8 编码）的 SHA-256 十六进制摘要。"""
    return sha256_hex(text.encode("utf-8"))


def normalize_content(text):
    """只规范化正文的换行、行尾空白和首尾空行，不改动正文内部字符。"""
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    text = "\n".join(line.rstrip(" \t") for line in text.split("\n"))
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


# ---------------------------------------------------------------------------
# 帖子解析
# ---------------------------------------------------------------------------
def _line_without_eol(line):
    """只去掉一行自带的一个换行符，不改变该行的其他字符。"""
    if line.endswith("\r\n"):
        return line[:-2]
    if line.endswith("\r") or line.endswith("\n"):
        return line[:-1]
    return line


def _remove_post_separator(prefix):
    """从签名块之前的内容中移除 render_post 写入的两个布局换行。"""
    match = re.search(r"(?:\r\n|\r|\n){2}\Z", prefix)
    if match is None:
        return prefix
    return prefix[:match.start()]


def _parse_compact_payload(payload_text):
    """解析文本签名块，返回内部 payload；不是新格式时返回 None。"""
    lines = payload_text.strip("\r\n").splitlines()
    if len(lines) != 4:
        return None

    header = re.fullmatch(r"[ \t]*anon-leak v1 · post ([0-9]+)[ \t]*", lines[0])
    if header is None:
        return None

    def field(line, label):
        match = re.fullmatch(r"[ \t]*" + label + r"(?:[ \t]+(.*?))?[ \t]*", line)
        if match is None:
            return None
        value = match.group(1) or ""
        return re.sub(r"[ \t]+", "", value)

    prev = field(lines[1], "prev")
    chain = field(lines[2], "chain")
    proof = field(lines[3], "proof")
    if prev is None or not chain or not proof:
        return None

    return {
        "scheme": SCHEME,
        "hash": HASH_NAME,
        "index": int(header.group(1)),
        "prev": prev,
        "value": chain,
        "bind": proof,
        "_compact": True,
    }


def _split_compact_post(raw_text):
    """从新格式帖子中取出正文和文本签名块；不是新格式时返回 None。"""
    lines = raw_text.splitlines(keepends=True)
    offsets = []
    offset = 0
    for line in lines:
        offsets.append(offset)
        offset += len(line)

    for i in range(len(lines) - 3):
        block = "".join(lines[i:i + 4])
        if _parse_compact_payload(block) is None:
            continue
        if any(_line_without_eol(line).strip() for line in lines[i + 4:]):
            continue
        content = _remove_post_separator(raw_text[:offsets[i]])
        return content, block.rstrip("\r\n")
    return None


def _parse_signed_payload(payload_text):
    """解析 anon-leak v2 签名记录；不是 v2 格式时返回 None。"""
    lines = payload_text.strip("\r\n").splitlines()
    if len(lines) != 7:
        return None
    header = re.fullmatch(r"[ \t]*anon-leak v2 · post ([0-9]+)[ \t]*", lines[0])
    if header is None:
        return None

    labels = ("id", "key", "chain", "prev", "hash", "sign")
    values = []
    for line, label in zip(lines[1:], labels):
        match = re.fullmatch(
            r"[ \t]*" + label + r"(?:[ \t]+(.*?))?[ \t]*", line
        )
        if match is None:
            return None
        values.append(re.sub(r"[ \t]+", "", match.group(1) or "").lower())

    record_id, author, chain_id, prev_id, content_hash, signature = values
    try:
        if (len(record_id) != 64 or len(author) != 64 or
                len(chain_id) != 64 or len(content_hash) != 64 or
                len(signature) != 128 or
                (prev_id and len(prev_id) != 64)):
            return None
        for value in (record_id, author, chain_id, content_hash, signature):
            bytes.fromhex(value)
        if prev_id:
            bytes.fromhex(prev_id)
    except ValueError:
        return None

    return {
        "scheme": anon_crypto.SIGNED_SCHEME,
        "hash": HASH_NAME,
        "normalization": anon_crypto.NORMALIZATION_VERSION,
        "index": int(header.group(1)),
        "author": author,
        "chain_id": chain_id,
        "prev_id": prev_id,
        "content_hash": content_hash,
        "signature": signature,
        "record_id": record_id,
        "_signed_v2": True,
    }


def _split_signed_post(raw_text):
    """从 v2 帖子中取出正文和七行签名记录；不是 v2 格式时返回 None。"""
    lines = raw_text.splitlines(keepends=True)
    offsets = []
    offset = 0
    for line in lines:
        offsets.append(offset)
        offset += len(line)
    for i in range(len(lines) - 6):
        block = "".join(lines[i:i + 7])
        if _parse_signed_payload(block) is None:
            continue
        if any(_line_without_eol(line).strip() for line in lines[i + 7:]):
            continue
        content = _remove_post_separator(raw_text[:offsets[i]])
        return content, block.rstrip("\r\n")
    return None


def split_post(raw_text):
    """把帖子文件文本拆成 (正文, payload 文本)。

    支持新的文本签名块和旧版 BEGIN/END JSON 块。正文只移除帖子格式
    自带的两个布局换行，不会在这里被规范化。找不到签名块时返回
    (None, None)。
    """
    signed = _split_signed_post(raw_text)
    if signed is not None:
        return signed

    compact = _split_compact_post(raw_text)
    if compact is not None:
        return compact

    begin_start = None
    begin_end = None
    end_start = None
    offset = 0
    for line in raw_text.splitlines(keepends=True):
        line_end = offset + len(line)
        s = _line_without_eol(line).strip()
        if s == BEGIN_MARK:
            begin_start = offset
            begin_end = line_end
        elif s == END_MARK:
            end_start = offset
            break
        offset = line_end
    if begin_start is None or end_start is None or begin_start >= end_start:
        return None, None
    content = _remove_post_separator(raw_text[:begin_start])
    payload_text = raw_text[begin_end:end_start]
    return content, payload_text


def load_post_file(path):
    """读取并解析单个帖子文件，返回 (正文, payload 字典)。

    支持新的文本签名块和旧版 ANON CHAIN JSON 标记块。文件不存在、编码
    错误、缺少签名块或旧版 JSON 解析失败时，打印错误并以退出码 2 退出。
    """
    if not os.path.exists(path):
        print(f"error: cannot read file: {path} (not found)", file=sys.stderr)
        sys.exit(2)
    try:
        # newline="" 保留渠道带来的原始换行，供严格模式逐字节验证。
        with open(path, "r", encoding="utf-8", newline="") as f:
            raw = f.read()
    except (OSError, UnicodeDecodeError) as exc:
        print(f"error: cannot read file: {path} ({exc})", file=sys.stderr)
        sys.exit(2)

    content, payload_text = split_post(raw)
    if content is None:
        print(f"error: missing post signature block: {path}", file=sys.stderr)
        sys.exit(2)

    payload = _parse_signed_payload(payload_text)
    if payload is None:
        payload = _parse_compact_payload(payload_text)
    if payload is None:
        try:
            payload = json.loads(payload_text)
        except ValueError as exc:
            print(f"error: payload JSON parse failed: {path} ({exc})", file=sys.stderr)
            sys.exit(2)

    return content, payload


# ---------------------------------------------------------------------------
# 帖子校验
# ---------------------------------------------------------------------------
def _verify_signed_post(name, content, payload, expected_prev, strict,
                        expected_author, expected_chain_id):
    """校验 anon-leak v2 匿名签名记录。"""
    index = payload.get("index", "?")
    result = {
        "name": name,
        "index": index,
        "ok": True,
        "value": None,
        "record_id": payload.get("record_id", ""),
        "checks": {"hash": True, "sign": True, "chain": True},
        "errors": [],
        "detail": [],
        "authenticated": True,
    }
    required = [
        "scheme", "hash", "normalization", "index", "author", "chain_id",
        "prev_id", "content_hash", "signature", "record_id",
    ]
    missing = [key for key in required if key not in payload]
    if missing:
        result["ok"] = False
        result["authenticated"] = False
        result["checks"]["sign"] = False
        message = "signed record missing fields: " + ", ".join(missing)
        result["errors"].append({"code": "missing", "msg": message})
        result["detail"].append((False, message))
        return result

    if payload["scheme"] != anon_crypto.SIGNED_SCHEME:
        result["ok"] = False
        result["authenticated"] = False
        result["checks"]["sign"] = False
        result["errors"].append({"code": "scheme", "msg": "signed record scheme mismatch"})
        return result
    if payload["hash"] != HASH_NAME:
        result["ok"] = False
        result["authenticated"] = False
        result["checks"]["sign"] = False
        result["errors"].append({"code": "hash", "msg": "signed record hash algorithm mismatch"})
        return result
    if payload["normalization"] != anon_crypto.NORMALIZATION_VERSION:
        result["ok"] = False
        result["authenticated"] = False
        result["checks"]["sign"] = False
        result["errors"].append({"code": "normalization", "msg": "unsupported normalization version"})
        return result

    try:
        author = bytes.fromhex(payload["author"])
        chain_id = bytes.fromhex(payload["chain_id"])
        prev_id = bytes.fromhex(payload["prev_id"]) if payload["prev_id"] else b""
        displayed_hash = bytes.fromhex(payload["content_hash"])
        signature = bytes.fromhex(payload["signature"])
        if (len(author) != 32 or len(chain_id) != 32 or
                len(displayed_hash) != 32 or len(signature) != 64 or
                (prev_id and len(prev_id) != 32)):
            raise ValueError("invalid signed field length")
        message = anon_crypto.record_message(
            chain_id, payload["index"], author, prev_id, displayed_hash
        )
    except (ValueError, TypeError):
        result["ok"] = False
        result["authenticated"] = False
        result["checks"]["sign"] = False
        result["errors"].append({"code": "format", "msg": "invalid signed record encoding"})
        return result

    if not anon_crypto.verify(author, message, signature):
        result["ok"] = False
        result["authenticated"] = False
        result["checks"]["sign"] = False
        result["detail"].append((False, "signature mismatch"))
        result["errors"].append({"code": "signature", "msg": "signature mismatch"})
    else:
        result["detail"].append((True, "signature ok"))

    expected_hash = hashlib.sha256(
        (content if strict else normalize_content(content)).encode("utf-8")
    ).digest()
    if displayed_hash == expected_hash:
        result["detail"].append((True, "content hash ok"))
    else:
        result["ok"] = False
        result["checks"]["hash"] = False
        result["detail"].append((False, "content hash mismatch"))
        result["errors"].append({
            "code": "content_hash",
            "msg": "content_hash mismatch (post tampered)",
            "expected": expected_hash.hex(),
            "actual": displayed_hash.hex(),
        })

    computed_id = anon_crypto.make_record_id(message, signature).hex()
    result["record_id"] = computed_id
    if computed_id != payload["record_id"]:
        result["ok"] = False
        result["checks"]["chain"] = False
        result["detail"].append((False, "record id mismatch"))
        result["errors"].append({
            "code": "record_id",
            "msg": "record id mismatch",
            "expected": computed_id,
            "actual": payload["record_id"],
        })

    if index == 1:
        if prev_id == b"":
            result["detail"].append((True, "genesis ok"))
        else:
            result["ok"] = False
            result["checks"]["chain"] = False
            result["errors"].append({"code": "anchor", "msg": "genesis prev must be empty"})
    else:
        if expected_prev is None:
            result["ok"] = False
            result["checks"]["chain"] = False
            result["errors"].append({
                "code": "chain",
                "msg": "missing previous signed record for post %s" % index,
            })
        elif payload["prev_id"] != expected_prev:
            result["ok"] = False
            result["checks"]["chain"] = False
            result["errors"].append({
                "code": "chain",
                "msg": "prev record id mismatch",
                "expected": expected_prev,
                "actual": payload["prev_id"],
            })
        else:
            result["detail"].append((True, "previous signed record ok"))

    if expected_author is not None and payload["author"] != expected_author:
        result["ok"] = False
        result["checks"]["chain"] = False
        result["errors"].append({
            "code": "author",
            "msg": "author public key changed within chain",
            "expected": expected_author,
            "actual": payload["author"],
        })
    if expected_chain_id is not None and payload["chain_id"] != expected_chain_id:
        result["ok"] = False
        result["checks"]["chain"] = False
        result["errors"].append({
            "code": "chain_id",
            "msg": "chain id changed within signed chain",
            "expected": expected_chain_id,
            "actual": payload["chain_id"],
        })
    return result


def verify_post(name, content, payload, expected_prev, strict=False,
                expected_author=None, expected_chain_id=None):
    """校验单帖，返回结构化结果（不直接打印）。

    name 为展示用文件名；expected_prev 为上一帖公开的 value（第 1 帖或
    缺失上一帖时传 None）。返回字典：
      name, index, ok, value, checks:{hash,bind,chain}, errors, detail
    默认模式兼容规范化前后的正文哈希，strict 模式只校验原始正文。
    """
    if payload.get("_signed_v2"):
        return _verify_signed_post(
            name, content, payload, expected_prev, strict,
            expected_author, expected_chain_id
        )

    index = payload.get("index", "?")
    result = {
        "name": name,
        "index": index,
        "ok": True,
        "value": None,
        "checks": {"hash": True, "bind": True, "chain": True},
        "errors": [],
        "detail": [],
        "authenticated": False,
    }

    required = ["scheme", "hash", "index", "prev", "value", "bind"]
    if not payload.get("_compact"):
        required.append("content_hash")
    missing = [k for k in required if k not in payload]
    if missing:
        result["ok"] = False
        result["errors"].append({"code": "missing", "msg": f"payload missing fields: {', '.join(missing)}"})
        result["detail"].append((False, f"payload missing fields: {', '.join(missing)}"))
        return result

    if payload["scheme"] != SCHEME:
        result["ok"] = False
        result["errors"].append({"code": "scheme", "msg": f"scheme mismatch: expected {SCHEME!r}, got {payload['scheme']!r}"})
        result["detail"].append((False, "scheme mismatch"))
        return result
    if payload["hash"] != HASH_NAME:
        result["ok"] = False
        result["errors"].append({"code": "hash", "msg": f"hash mismatch: expected {HASH_NAME!r}, got {payload['hash']!r}"})
        result["detail"].append((False, "hash algorithm mismatch"))
        return result

    idx = payload["index"]
    value = payload["value"]
    prev = payload["prev"]
    result["value"] = value

    # 默认依次尝试规范化正文和原始正文；严格模式只接受原始正文。
    content_hashes = [sha256_text(content if strict else normalize_content(content))]
    if not strict:
        content_hashes.append(sha256_text(content))

    if payload.get("_compact"):
        # 新格式只保存 proof=bind，content_hash 由候选正文现场计算。
        matched_hash = None
        for candidate_hash in content_hashes:
            candidate_bind = sha256_text(value + "|" + candidate_hash)
            if payload["bind"] == candidate_bind:
                matched_hash = candidate_hash
                break
        if matched_hash is not None:
            result["detail"].append((True, "content proof ok"))
        else:
            expected_bind = sha256_text(value + "|" + content_hashes[0])
            result["ok"] = False
            result["checks"]["hash"] = False
            result["detail"].append((False, "content proof mismatch"))
            result["errors"].append({
                "code": "content_hash",
                "msg": "content_hash mismatch (post tampered)",
                "expected": expected_bind,
                "actual": payload["bind"],
            })
    else:
        # 兼容旧 JSON payload：分别校验 content_hash 和 bind。
        expected_content_hash = content_hashes[0]
        if payload["content_hash"] in content_hashes:
            result["detail"].append((True, "content hash ok"))
        else:
            result["ok"] = False
            result["checks"]["hash"] = False
            result["detail"].append((False, "content hash mismatch"))
            result["errors"].append({
                "code": "content_hash",
                "msg": "content_hash mismatch (post tampered)",
                "expected": expected_content_hash,
                "actual": payload["content_hash"],
            })

        expected_bind = sha256_text(value + "|" + payload["content_hash"])
        if payload["bind"] == expected_bind:
            result["detail"].append((True, "bind ok"))
        else:
            result["ok"] = False
            result["checks"]["bind"] = False
            result["detail"].append((False, "bind mismatch"))
            result["errors"].append({
                "code": "bind",
                "msg": "bind mismatch",
                "expected": expected_bind,
                "actual": payload["bind"],
            })

    # 链值连续 / 锚点
    if idx == 1:
        if prev == "":
            result["detail"].append((True, "anchor ok"))
        else:
            result["ok"] = False
            result["checks"]["chain"] = False
            result["detail"].append((False, "anchor broken: post 1 prev must be empty"))
            result["errors"].append({"code": "anchor", "msg": "anchor broken: post 1 prev must be empty"})
    else:
        if expected_prev is None:
            result["ok"] = False
            result["checks"]["chain"] = False
            result["detail"].append((False, f"missing post {idx - 1}: index not continuous"))
            result["errors"].append({"code": "chain", "msg": f"missing post {idx - 1}: index not continuous"})
        elif prev == expected_prev and sha256_text(value) == prev:
            result["detail"].append((True, "chain continuous"))
        else:
            result["ok"] = False
            result["checks"]["chain"] = False
            result["detail"].append((False, "chain broken: SHA256(value) != prev"))
            result["errors"].append({
                "code": "chain",
                "msg": "SHA256(value) != prev",
                "expected": expected_prev,
                "actual": prev,
            })

    return result


# ---------------------------------------------------------------------------
# 链条校验
# ---------------------------------------------------------------------------
def verify_chain(posts, strict=False):
    """对已载入的帖子列表按 index 排序后整体校验，返回 (all_ok, results)。

    posts 为 [(name, content, payload), ...] 列表；results 为按展示顺序排列的
    每个帖子的 verify_post 结果字典。strict 会传递给逐帖校验。
    """
    results = []
    if not posts:
        return False, results

    try:
        ordered = sorted(posts, key=lambda t: t[2]["index"])
    except (KeyError, TypeError):
        return False, results

    all_ok = True
    expected_prev = None
    expected_author = None
    expected_chain_id = None
    expect_index = 1
    for name, content, payload in ordered:
        idx = payload.get("index")
        if idx != expect_index:
            res = verify_post(
                name, content, payload, None, strict=strict,
                expected_author=expected_author,
                expected_chain_id=expected_chain_id,
            )
            res["ok"] = False
            res["errors"].insert(0, {"code": "gap", "msg": f"index not continuous: expected {expect_index}, got {idx}"})
            res["detail"].insert(0, (False, f"index not continuous: expected {expect_index}, got {idx}"))
            results.append(res)
            all_ok = False
            if isinstance(idx, int):
                expect_index = idx + 1
            continue
        res = verify_post(
            name, content, payload, expected_prev, strict=strict,
            expected_author=expected_author,
            expected_chain_id=expected_chain_id,
        )
        results.append(res)
        all_ok = all_ok and res["ok"]
        if payload.get("_signed_v2"):
            if expected_author is None:
                expected_author = payload.get("author")
                expected_chain_id = payload.get("chain_id")
            expected_prev = res.get("record_id")
        else:
            expected_prev = res.get("value")
        expect_index += 1

    return all_ok, results


# ---------------------------------------------------------------------------
# 结果渲染
# ---------------------------------------------------------------------------
def print_results(results, ok):
    """打印紧凑验证表格与总结（ASCII，颜色仅在 TTY 生效）。"""
    if not results:
        print(color("verify: FAIL", RED))
        print("  no posts to verify")
        return

    def cell(text, state):
        if state is None:
            return color(text.ljust(6), YELLOW)
        return color(text.ljust(6), GREEN if state else RED)

    print(f"{'POST':<6} {'HASH':<6} {'SIGN':<6} {'CHAIN':<6}")
    for r in results:
        idx = r["index"]
        post = f"{idx:02d}" if isinstance(idx, int) else str(idx)
        c = r["checks"]
        sign = c.get("sign", None)
        sign_text = "n/a" if sign is None else ("ok" if sign else "FAIL")
        print(f"{post:<6} {cell('ok' if c['hash'] else 'FAIL', c['hash'])} "
              f"{cell(sign_text, sign)} "
              f"{cell('ok' if c['chain'] else 'FAIL', c['chain'])}")
    print()
    print_summary(ok, results)


def print_summary(ok, results):
    """打印验证总结（不含表格）；失败时附带错误详情。"""
    if ok:
        n = len(results)
        if all(r.get("authenticated") for r in results):
            print(color(
                f"verify: pass ({n} posts, signed chain, order ok, no tamper)",
                GREEN,
            ))
        else:
            print(color(
                f"verify: pass ({n} posts, legacy checksum only, no author signature)",
                YELLOW,
            ))
    else:
        print(color("verify: FAIL", RED))
        for r in results:
            for e in r["errors"]:
                print(f"  {r['name']}: {e['msg']}")
                if e.get("expected") is not None:
                    print(f"  expected  {e['expected']}")
                    print(f"  actual    {e['actual']}")


def print_verbose(results):
    """逐帖打印详细验证过程（--verbose 时使用，ASCII）。"""
    for r in results:
        idx = r["index"]
        print(f"--- post {idx} ({r['name']}) ---")
        for good, text in r["detail"]:
            mark = "ok" if good else "FAIL"
            print(f"  {color(mark, GREEN if good else RED)}  {text}")


# ---------------------------------------------------------------------------
# 目录收集与入口
# ---------------------------------------------------------------------------
def collect_dir(dirpath):
    """收集目录下所有 .txt 文件路径，按文件名排序返回。

    目录不存在或无 .txt 文件时打印中文错误并以退出码 2 退出。
    """
    if not os.path.isdir(dirpath):
        print(f"error: directory not found: {dirpath}", file=sys.stderr)
        sys.exit(2)
    names = sorted(
        n for n in os.listdir(dirpath)
        if n.endswith(".txt") and n != "README.txt"
    )
    if not names:
        print(f"error: no .txt post files in directory: {dirpath}", file=sys.stderr)
        sys.exit(2)
    return [os.path.join(dirpath, n) for n in names]


def parse_args(argv=None):
    """解析命令行参数，返回 argparse.Namespace。"""
    parser = argparse.ArgumentParser(
        prog="chain_verify.py",
        description="anon-leak reader: verify anonymous hash-chain posts",
    )
    parser.add_argument("files", nargs="*", help="post files to verify")
    parser.add_argument("--dir", dest="directory", metavar="DIR", help="verify all .txt files in DIR")
    parser.add_argument("-v", "--verbose", action="store_true", help="print per-post detail")
    parser.add_argument("-q", "--quiet", action="store_true", help="print only the result line")
    parser.add_argument("--no-color", action="store_true", help="disable ANSI colors")
    parser.add_argument("--strict", action="store_true", help="verify raw content without normalization")
    return parser.parse_args(argv)


def main(argv=None):
    """程序入口：载入帖子、整体校验、按结果打印并设置退出码。"""
    args = parse_args(argv)
    set_output(verbose=args.verbose, quiet=args.quiet, color_enabled=not args.no_color)

    if args.directory:
        paths = collect_dir(args.directory)
    elif args.files:
        paths = args.files
    else:
        print("error: provide post files or --dir DIR", file=sys.stderr)
        print("usage: chain_verify.py file1.txt [file2.txt ...]  or  chain_verify.py --dir DIR", file=sys.stderr)
        sys.exit(2)

    posts = []
    for p in paths:
        content, payload = load_post_file(p)
        posts.append((os.path.basename(p), content, payload))

    ok, results = verify_chain(posts, strict=args.strict)
    if VERBOSE:
        print_verbose(results)
        print()
    if QUIET:
        print("verify: pass" if ok else "verify: FAIL")
    else:
        print_results(results, ok)
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
