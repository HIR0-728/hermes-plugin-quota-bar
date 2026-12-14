# hermes-plugin-quota-bar

Hermes Desktop のステータスバーに、Claude と ChatGPT/Codex の使用状況・週間残量を表示するプラグインです。CLI / TUI / メッセージングでは `/quota` コマンドで同じ情報を確認できます。読み取り専用で、エージェントのツールやフックは追加しません。

- 画面: `desktop/plugin.js`(ステータスバーのチップ)
- バックエンド: `dashboard/plugin_api.py`(`GET /api/plugins/quota-bar/quota`)
- コマンド: `__init__.py`(`/quota` で週間使用量とリセット日時、`/quota refresh` でキャッシュを無視して再取得)
- 外部に出すのはラベル・使用率・リセット時刻のみです。トークン、メールアドレス、プロバイダの生データは返しません。

## インストール

```
hermes plugins install HIR0-728/hermes-plugin-quota-bar --enable
```

リポジトリ直下がプラグイン本体です。更新は `hermes plugins update quota-bar` です。

`/quota` はゲートウェイ起動時に登録されます。インストール・更新後は Desktop(またはゲートウェイ)を再起動してください。

## 使い方

使用率は、そのプロファイルが実際に使っているアカウントのものです(Claude は `claude-subscription-directsdk-experimental` が入っていればその Claude Code ログイン、Codex はエージェントと同じ認証情報)。取得結果は 2 分キャッシュします。

### Desktop: ステータスバーのチップ

```
Claude 7% · GPT 54%
```

- 表示は**週間枠の使用率**です。モデル別の枠(例: Sonnet の週間枠)より、アカウント全体の週間枠を優先します。
- 週間使用率が 85% 以上で末尾に `!` が付きます。取得できない場合は `—` です。
- アカウント全体の短時間枠を使い切った場合だけ、該当するサービス名の横に警告アイコンを表示します。アイコンにカーソルを合わせると、上限に達したこととリセット日時（取得できた場合）が分かります。
- クリックすると、枠ごとの**残量**・バー・リセット日時を表示します。「更新」でキャッシュを無視して再取得します。
- 5 分ごとに自動で再取得します。
- **見ているチャットのプロファイル**に追従します。Bot 画面で別のプロファイルの Bot を開くと、そのプロファイルの使用状況に切り替わります(ポップアップの見出しにプロファイル名が出ます)。内部では、そのプロファイルのゲートウェイへ `plugin.quota-bar.read` を送っています。この RPC がない古い Hermes では、アクティブなプロファイルの REST に戻ります。
- キャッシュ(120 秒)はプロファイルごとに分かれています。

### CLI / TUI / メッセージング: `/quota`

```
/quota            # 週間使用率とリセット日時
/quota refresh    # キャッシュを無視して再取得
```

出力例:

```
週間使用量（default）: Claude 7% · GPT 54%
リセット: Claude 12/11 12:59 · GPT 12/10 17:26
```

- 1 行目の括弧内はプロファイル名です。使用率の選び方と `!` の基準はチップと同じです。
- 取得できないプロバイダは `—` と表示し、3 行目以降に理由(例: `GPT: not signed in`)を出します。
- リセット日時はゲートウェイを実行しているマシンのタイムゾーンで表示します。

### 共有枠について

ChatGPT と Codex は同じ枠を共有するため、まとめて `GPT` と表示します(Codex のモデル別の枠があれば、Desktop の詳細に別の行で出ます)。Claude もチャットと Claude Code で同じ枠です。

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
