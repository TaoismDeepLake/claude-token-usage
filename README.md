# Token 用量

Claude Code 插件：在侧边面板里看每个对话用了多少 token，其中多少命中缓存。支持 Claude Code、Codex、Antigravity（agy），装了哪个就显示哪个。只读本机日志，不联网，不上传。

需要 Python 3.8 或更新版本（不用装别的库），以及支持面板的较新版 Claude Code（在 2.1.358 上测过）。

## 安装

在终端里运行：

```shell
claude plugin install token-usage --marketplace TaoismDeepLake/claude-token-usage
```

或者在 Claude Code 终端对话里输入 `/plugin install token-usage --marketplace TaoismDeepLake/claude-token-usage`，问是否添加来源时按 `y`。

桌面版：点输入框旁的 +，选 Plugins，Add marketplace 填 `TaoismDeepLake/claude-token-usage`，再 Add plugin。

新开一个对话，面板会自己打开一次；以后输入 `/tokens` 打开。卸载用 `claude plugin uninstall token-usage@token-usage`。

## 面板里的数字

- 四类互不重叠：新输入、写缓存、读缓存、输出（含思考）。
- 时间范围按对话的最后活动时间筛选，数字是整个对话从头到现在的。
- 点一行标题可以展开明细。
- “按 API 价约 $”只有 Claude 有，用来比较轻重，不是实际扣费，也不是订阅额度。价格在 `token_usage.py` 开头的 `PRICE`，会变，以官网为准。
- 看不到云端会话、别的电脑和已被清理的日志。
- agy 的日志格式没有公开说明，字段是对照明文日志认出来的，软件更新后可能失效。

第一次统计要读完所有日志，日志多的话要等一会儿；之后只读有变化的文件。解析缓存在 `~/.cache/token-usage`，删掉会自动重建。

## 不装插件，直接在命令行用

`python token_usage.py`，可加 `--days 30`、`--top 30`、`--app claude|codex|agy`、`--find 标题里的字`、`--csv 文件.csv`。

## 许可证

[MIT](LICENSE)
