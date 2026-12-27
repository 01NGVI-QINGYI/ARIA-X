<p align="right">
  <a href="README.md">简体中文</a> · <a href="README.en.md">English</a> · <strong>日本語</strong>
</p>

<p align="center">
  <img src="assets/console-shield-logo.svg" width="96" alt="ARIA-X コンソールと共通のシールドロゴ">
</p>

<h1 align="center">ARIA-X</h1>

<p align="center">
  <strong>Autonomous Reasoning &amp; Investigation Agent, eXtended</strong><br>
  自律的な調査から検証可能な成果へ。推論・実行・証拠管理を統合するセキュリティ研究エンジン
</p>

<p align="center">
  By <strong>01NGVI-QINGYI</strong>
</p>

<p align="center">
  <img alt="license" src="https://img.shields.io/badge/license-AGPL--3.0-blue">
  <img alt="python" src="https://img.shields.io/badge/python-3.11%2B-3776AB">
  <img alt="dependencies" src="https://img.shields.io/badge/dependencies-standard%20library%20only-2ea44f">
  <img alt="version" src="https://img.shields.io/badge/version-v0.9.0-orange">
  <a href="https://01ngvi-qingyi.github.io/ARIA-X/"><img alt="Live Demo" src="https://img.shields.io/badge/Live%20Demo-GitHub%20Pages-205cc4"></a>
</p>

<p align="center">
  <strong>▶ オンライン対話デモ（GitHub Pages）：<a href="https://01ngvi-qingyi.github.io/ARIA-X/">ARIA-X v0.9.0 Web コンソールを体験 →</a></strong><br>
  <sub>ブラウザ完結の合成データ · リアルタイム実行デモ・探索グラフ操作・承認・Import AI・日英中＆ライト/ダーク切替対応</sub>
</p>

<p align="center">
  <a href="https://01ngvi-qingyi.github.io/ARIA-X/">
    <img src="assets/console-overview.ja.png" alt="ARIA-X v0.9.0 ローカル Web コンソール概要（ライトテーマ）— クリックしてオンラインデモを起動" width="100%">
  </a>
</p>
<p align="center">
  <sub>クリックしてブラウザデモを起動 · CDN ゼロ 3 カラム UI · 変更履歴は <a href="CHANGELOG.md">CHANGELOG.md</a></sub>
</p>

---

## 概要

**ARIA-X** は、自律的な推論、制御されたツール実行、証拠の記録を一つのワークフローに統合する、**監査可能な状態空間推論エンジン**です。ローカルおよび隔離された実験環境でのセキュリティ研究を支援し、調査の意図から検証結果、レポートまでを追跡できます。実行時は **CPython 3.11 以上の標準ライブラリのみ**で動作します。

ARIA-X は **ARTEX、Cairn、PentAGI** の設計思想を取り入れ、標準ライブラリのみで独立実装した Python ランタイムです（詳細は [NOTICE.md](NOTICE.md)・[THIRD_PARTY.md](THIRD_PARTY.md)・[docs/FUSION.md](docs/FUSION.md)）：

<p align="center">
  <img src="assets/lineage.ja.svg" alt="ARIA-X 設計系譜と統合図" width="100%">
</p>

| 参考元 | 取り入れた設計思想 | ライセンス |
| :--- | :--- | :--- |
| **[ARTEX](https://github.com/Autumn-27)** | デュアルグラフ、Planner 単一意図、Todo・承認ゲート | AGPL-3.0 |
| **[Cairn](https://github.com/oritera/Cairn)** | `Fact/Intent/Hint` 黒板、OODA 状態空間探索 | AGPL-3.0 |
| **[PentAGI](https://github.com/vxcontrol/pentagi)** | 専門エージェント委任、LLM ルータ、隔離実行と記憶 | MIT |

## 主な機能（v0.9.0）

- **デュアルグラフによる状態管理**：探索ノード・エッジと資産・アンカーを SQLite に保存し、事実・仮説・発見事項を追跡します。
- **実行予算に基づく自律的な探索**：`bootstrap → reason → dispatch → explore → persist → report` の処理を、時間・モデル呼び出し・トークン・ツール呼び出しなどの予算と空転検出で制御します。
- **役割別マルチエージェント構成**：Planner、Bootstrap、Worker、Reporter と、`researcher` / `coder` / `adviser` / `memorist` の専門エージェントを分離します。
- **35 種類の内蔵ツール**：ファイル・ターミナル操作、HTTP/DNS/TCP/TLS 検証、ブラックボード・資産管理、検索、専門エージェントへの委任、目標検証などを提供します。
- **競合検証・証跡リプレイ・通知連携（v0.9.0）**：`race_http` は `threading.Barrier` 同期の 2〜20 並列リクエストで TOCTOU 競合を検出し、`http_replay` は安全な HTTP 転送層経由で証跡を再送（`[REDACTED]` 資格情報は除外・名前付きセッション連携対応）、`notify_findings` は飛書／DingTalk／WeCom／Slack／Telegram／汎用 Webhook へマスク済み通知を送出します（内部／メタデータ SSRF 遮断）。
- **信頼性制御面・Worker Debrief・二重セッション IDOR 検証（v0.8.0–v0.8.5）**：ノイズ制御（`scope.noise_profile`：burst/jitter/429-503 バックオフ・`http_request` 同時実行数上限）、複数プロファイル LLM フェイルオーバーと 400 拒否自動切替、3 回連続失敗サーキットブレーカー、`safety.approval_rules`、非標準 IPv4 正規化、Worker Debrief 永続化、オフライン比較ツール `diff_identity` を備えます。
- **ローカル Web コンソール（v0.7.0）**：標準では `127.0.0.1:8787` にバインドし、外部 CDN ゼロでライト／ダーク両テーマの 3 カラム UI、SSE ライブ指揮ドロワー、カバレッジ＆攻撃チェーン画面、直ズーム探索グラフ、左サイドバーの「Import AI」モデル設定および Web 再開機能を提供します。ブラウザ言語から `English` / `简体中文` / `日本語` を自動判定し、左下コントロールで切替可能です（表示ラベルのみ切替、レポート本文は維持）。
- **AD 拡張・多段攻撃チェーン・資格情報検証（v0.6.0）**：`ad_scan` に LDAP 匿名バインドと Kerberos 88 検証を追加し、`import_impacket`（secretsdump / getuserspns・ハッシュはマスク）、三重ゲート `credential_test`、多段攻撃チェーン合成、階層型ブラックボード圧縮、および第 1 段階 Prompt Injection マーカー検出（`safety.injection_markers`）を実装しました。
- **AD 探索・Loot パイプライン・ターミナル範囲認可（v0.5.0–v0.5.1）**：`ad_scan`（SMB）の CIDR 単位 fail-closed 認可、高精度資格情報パターン（JWT / GitLab / Slack / Google 等）の自動 Loot 通知（値は永続化しない・操作者指示優先）、カバレッジ認識計画、およびターミナル CIDR／範囲チェックを備えます。
- **スキャン取り込み・ステートフル HTTP セッション（v0.4.0–v0.4.1）**：`import_scan` による nmap / nuclei / ffuf 構造化出力のオフライン取り込みと、`http_request` / `web_probe` での名前付き Cookie セッション、ソフト 404 正規化、`follow_redirects` 初ホップ制御、スコープ外リダイレクト証拠保全に対応します。
- **3 言語証拠レポートテンプレート（v0.2.0）**：SQLite、JSONL イベント・監査記録に加えて `report.md`、`report.html`、`findings.json` を出力します。`aria_x.report.render` は明示的な `en` / `zh-CN` / `ja` テンプレートに対応しつつ、既存の CLI / Demo 入口では既定で英語の固定見出しを使用します。
- **対話型 PTY セッション（v0.1.1）**：`session_open`、`session_send`、`session_read`、`session_close`、`session_list` により、対話が必要なターミナルプログラムを隔離されたローカル実験環境で扱えます（Scope・コマンドポリシー・承認ゲート適用、同時実行は最大 4 件）。
- **統合された実行制御**：対象 Scope のホワイトリスト（HTTP リダイレクト各ホップ再検証、ターミナル CIDR／範囲チェック、`safety.allow_public_targets = false` 時の名前解決失敗ホスト拒否）、作業ディレクトリ制限、`local` / `docker` / `mock` サンドボックス、および `auto` / `ask` / `deny` 承認ポリシーを備えます。
- **複数 LLM Provider**：OpenAI 互換 API（DeepSeek / GLM / MiniMax / OpenAI 等）、Anthropic、Ollama、Mock、Scenario に対応します。

## アーキテクチャ

<p align="center">
  <img src="assets/architecture.ja.svg" alt="ARIA-X v0.9.0 のアーキテクチャとメインループ" width="100%">
</p>

1 回の実行は `bootstrap → reason → dispatch → worker → persist → report` のメインループで進行し（[orchestrator.py](src/aria_x/engine/orchestrator.py)）、予算・タイムアウト・アイドル判定で収束を制御します。ツール実行は `ToolRegistry` に集約され、Scope・承認・監査を強制します。詳しくは [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) と [docs/SECURITY.md](docs/SECURITY.md) を参照してください。

## クイックスタート

**必要環境**：CPython 3.11 以上（`pip install` 不要）。

```bash
git clone https://github.com/01NGVI-QINGYI/ARIA-X.git && cd ARIA-X
./aria-x --version
./aria-x demo                 # API キー・ネット不要のローカルデモ（--serve / --quiet 対応）
bash scripts/verify.sh        # 全テストとオフラインデモを一括検証
```

カスタム実行時は `./aria-x init` で `configs/aria-x.toml` を生成し、`scope.authorized = true` と隔離対象・モデル（例：`deepseek-flash`）を設定します：

```bash
export ARIA_X_API_KEY="your-api-key"
./aria-x doctor --llm
./aria-x -c configs/aria-x.toml run --goal "ローカル実験環境の設定を検証し、証拠と報告を作成する"
./aria-x projects && ./aria-x report          # <RUN_ID> / --project-id 指定可（SQLite 読み取り専用）

# Web コンソール（127.0.0.1:8787 · 左サイドバー「Import AI」でランタイム設定可能）
export ARIA_X_AUTH_TOKEN="$(python3 -c 'import secrets; print(secrets.token_hex(16))')"
./aria-x serve --open
```

## コンソールの画面

v0.9.0 のローカル Web コンソールは、ライト／ダーク両テーマと 3 言語自動判定（`en` / `zh-CN` / `ja`）を備えています。以下の画面は隔離されたローカル実験環境の合成データ（`10.10.0.0/28`、`*.lab.test`）から取得しています（概要画面はページ上部を参照）。

<table>
  <tr>
    <td width="50%" align="center" valign="top">
      <img src="assets/console-graph.ja.png" alt="ARIA-X v0.9.0 探索グラフ（ダークテーマ）" width="100%"><br>
      <sub><strong>探索グラフ（ダークテーマ）</strong>：拡大フォントの階層カード、ホイール直ズーム、系統ハイライトと詳細インスペクタ</sub>
    </td>
    <td width="50%" align="center" valign="top">
      <img src="assets/console-coverage.ja.png" alt="ARIA-X v0.9.0 カバレッジ＆攻撃チェーン画面" width="100%"><br>
      <sub><strong>カバレッジ＆攻撃連鎖</strong>：資産カバレッジ率リング、未探索優先リスト、グラフ連携型の多段攻撃チェーン</sub>
    </td>
  </tr>
  <tr>
    <td width="50%" align="center" valign="top">
      <img src="assets/console-findings.ja.png" alt="ARIA-X v0.9.0 検出結果と証拠アンカー" width="100%"><br>
      <sub><strong>検出事項と証拠アンカー</strong>：深刻度別一覧、CVSS／信頼度、グラフ位置確認リンク</sub>
    </td>
    <td width="50%" align="center" valign="top">
      <img src="assets/console-ai-import.ja.png" alt="ARIA-X v0.9.0 AI モデル設定のインポートモーダル" width="100%"><br>
      <sub><strong>AI モデル設定モーダル</strong>：9 ベンダー公式プリセット、モデルチップ、サーバーメモリ保持 API キー管理</sub>
    </td>
  </tr>
</table>

## 実行制御と適用範囲

ARIA-X は、対象 Scope、承認ゲート、コマンドポリシー、監査ログを統合し、検証の手順と結果を追跡できる設計を採用しています。

**現行バージョンの設計範囲**：
- **証拠を伴う推論**：モデルによる探索と、ツール出力に基づく検証を組み合わせます。複雑な結論は研究者による確認を前提とします。
- **段階的な実行制御**：`CommandPolicy` はヒューリスティックなフィルタリングを担当します。プロセス隔離には Docker バックエンドを利用でき、サンプル設定および `aria-x init` が生成するテンプレートでは `sandbox.network = "none"` を既定とします（コード内蔵の `SandboxConfig` の既定値は `"bridge"`）。また、`docker/docker-compose.yml` を使用する場合は空でない `ARIA_X_AUTH_TOKEN` の明示的な設定が必須です（詳細は [docs/DEPLOYMENT.md](docs/DEPLOYMENT.md) を参照）。
- **ローカル研究への最適化**：SQLite WAL による状態管理を採用しています。第 1 段階の Prompt Injection マーカー検出は `safety.injection_markers` で提供済みで、分散クラスタ実行と専用分類器は今後の開発課題です。中断・予算超過した実行は `aria-x run --resume` または Web コンソールから再開できます。

**利用範囲**：本プロジェクトは完全に隔離されたローカル実験環境での学習、研究、原理検証を対象とします。オンラインサービスやネットワークシステムに対するスキャン・侵入テストには、所有権や許可の有無にかかわらず使用しないでください。詳細は [利用条件](README.en.md#license--usage-boundaries) と [セキュリティモデル](docs/SECURITY.md) を参照してください。

## ドキュメント

| 文書 | 内容 |
| :--- | :--- |
| [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) | 構成、状態モデル、API |
| [docs/FUSION.md](docs/FUSION.md) | 参考プロジェクトとの対応関係 |
| [docs/TOOLS.md](docs/TOOLS.md) | 35 ツールの仕様とリスク |
| [docs/SECURITY.md](docs/SECURITY.md) | 技術的な安全制御と制限 |
| [docs/DEPLOYMENT.md](docs/DEPLOYMENT.md) | 導入と実行環境 |
| [docs/ROADMAP.md](docs/ROADMAP.md) | 実装済み機能と今後の予定 |
| [CHANGELOG.md](CHANGELOG.md) | v0.9.0 までの変更履歴（競合検証・証跡リプレイ・通知・信頼性制御面・Web コンソール刷新・AD 連携など） |

## ライセンスと謝辞

ARIA-X は **AGPL-3.0-or-later** で公開されています。詳細は [LICENSE](LICENSE)、[NOTICE.md](NOTICE.md)、[THIRD_PARTY.md](THIRD_PARTY.md) を参照してください。ライセンス上の義務とプロジェクトの利用方針は区別して確認してください。

---

<p align="center">
  <sub>ARIA-X v0.9.0 · AGPL-3.0-or-later · 01NGVI-QINGYI · ローカルの隔離環境での学習・研究向け</sub>
</p>
