# hermes-plugin-quota-bar

Hermes Desktop のステータスバーに、Claude と ChatGPT/Codex の使用状況・週間残量を表示するプラグインです。読み取り専用で、エージェントのツールやフックは追加しません。

- 画面: `desktop/plugin.js`(ステータスバーのチップ)
- バックエンド: `dashboard/plugin_api.py`(`GET /api/plugins/quota-bar/quota`)
- 外部に出すのはラベル・使用率・リセット時刻のみです。トークン、メールアドレス、プロバイダの生データは返しません。

## インストール

```
hermes plugins install HIR0-728/hermes-plugin-quota-bar --enable
```

リポジトリ直下がプラグイン本体です。更新は `hermes plugins update quota-bar` です。

## 開発(macOS / Linux)

リポジトリを clone し、`~/.hermes/plugins/` からシンボリックリンクで参照します。編集がそのまま反映されます。

```
git clone https://github.com/HIR0-728/hermes-plugin-quota-bar.git
ln -s "$(pwd)/hermes-plugin-quota-bar" ~/.hermes/plugins/quota-bar
hermes plugins enable quota-bar
```

Windows では、開発せず使うだけなら上の `install` を使ってください。リンクが必要な場合は、ジャンクション(`mklink /J`)なら管理者権限も開発者モードも不要です。

## テスト

Hermes 本体のソース(`agent.account_usage` を参照するため)を `PYTHONPATH` に通して実行します。

```
PYTHONPATH=<hermes-agent のパス> uv run --no-project --with fastapi --with httpx --with pyyaml --with requests --with ruamel.yaml \
  python -m unittest discover -s tests
```

## ライセンス

MIT
