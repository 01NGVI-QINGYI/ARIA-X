<p align="right">
  <a href="README.md">简体中文</a> · <a href="README.en.md">English</a> · <strong>日本語</strong>
</p>

<p align="center">
  <img src="assets/console-shield-logo.svg" width="110" alt="ARIA-X コンソールと共通のシールドロゴ">
</p>

<h1 align="center">ARIA-X</h1>

<p align="center">
  <strong>Autonomous Reasoning &amp; Investigation Agent, eXtended</strong><br>
  自律的な調査から検証可能な成果へ。推論・実行・証拠管理を統合するセキュリティ研究エンジン
</p>

<p align="center">
  By <strong>01NGVI-QINGYI</strong><br>
  <sub>DeepSeek Harness（DeepSeek-V4.1-Flash-1017、DeepSeek-V4.1-Flash-1214、GLM-5.3）および Antigravity（gemini-4-neon）の支援を受けて開発</sub>
</p>

<p align="center">
  <img alt="license" src="https://img.shields.io/badge/license-AGPL--3.0-blue">
  <img alt="python" src="https://img.shields.io/badge/python-3.11%2B-3776AB">
  <img alt="dependencies" src="https://img.shields.io/badge/dependencies-standard%20library%20only-2ea44f">
  <img alt="version" src="https://img.shields.io/badge/version-v0.7.0-orange">
</p>

---

## 最新アップデート（v0.7.0）

**v0.7.0** ではローカル Web コンソールと制御 API を全面刷新しました（全履歴は [CHANGELOG.md](CHANGELOG.md) を参照）：

- **ライト／ダーク両対応の 3 カラム・オフライン Web コンソール**：折りたたみ左サイドバー、Container-Query 対応の中央ワークスペース、右側のリアルタイム指揮ドロワーを採用。ブラウザ言語の自動判定（`zh-CN` / `ja` / `en`）と左下の言語／テーマ切替に対応し、外部 CDN ゼロ・純粋 DOM で動作します。
- **左サイドバー「Import AI」ランタイム設定**：DeepSeek・GLM・MiniMax・Kimi・Qwen・OpenAI・Anthropic・Ollama・Mock の公式プリセットとモデルチップを内蔵し、役割別モデルや TOML/JSON/`.env` 貼り付けに対応。API キーはサーバーメモリ内のみに保持され永続化されません（`POST /api/config/llm`）。
- **カバレッジ＆攻撃チェーン画面（`Coverage & Chains`）**：新設の `GET /api/projects/{id}/coverage` により、資産探索カバレッジ率リング、未探索資産優先フィルタ、グラフノードへ直接移動できる多段攻撃チェーンを表示します。
- **大文字サイズ直ズーム探索グラフ＆SSE リアルタイムドロワー**：ホイール拡大縮小・ドラッグ移動・ちらつきなしの系統ハイライトに対応。承認キュー、アニメーション付き SSE ストリーム、Human Hint 入力ドック、Web 再開 API（`POST /api/projects|runs/{id}/resume`）を統合しました。
- **v0.6.0 の調査機能を継承**：`ad_scan` の LDAP/Kerberos、`import_impacket`、三重ゲート `credential_test`、多段攻撃チェーン合成、階層型ブラックボード圧縮、Prompt Injection マーカー検出（`safety.injection_markers`）を搭載しています。

---

## 概要

**ARIA-X** は、自律的な推論、制御されたツール実行、証拠の記録を一つのワークフローに統合する、**監査可能な状態空間推論エンジン**です。ローカルおよび隔離された実験環境でのセキュリティ研究を支援し、調査の意図から検証結果、レポートまでを追跡できます。実行時は **CPython 3.11 以上の標準ライブラリのみ**で動作します。

ARIA-X は **ARTEX、Cairn、PentAGI** の設計思想を取り入れ、永続化された状態モデル、実行制御、監査機構を備えた Python ランタイムとして独立に実装されています。

| 参考プロジェクト | 参考にした設計思想 | ライセンス |
| :--- | :--- | :--- |
| **[ARTEX](https://github.com/Autumn-27)**（Autumn-27、元のリポジトリは削除済み） | 探索グラフと資産グラフの分離、Planner による Intent 生成、Todo チェーン、実行トレース、承認ゲート | AGPL-3.0 |
| **[Cairn](https://github.com/oritera/Cairn)**（oritera） | `Fact / Intent / Hint` のブラックボード、OODA ループ、状態空間探索 | AGPL-3.0 |
| **[PentAGI](https://github.com/vxcontrol/pentagi)**（VXControl） | 専門エージェントの役割分担、LLM Provider 抽象化、サンドボックス、記憶検索 | MIT |

詳細な出典と設計上の相違点は [NOTICE.md](NOTICE.md)、[THIRD_PARTY.md](THIRD_PARTY.md)、[docs/FUSION.md](docs/FUSION.md) を参照してください。

### 設計系譜と統合図

```mermaid
flowchart LR
    subgraph UP["上流の設計思想"]
        C["Cairn (AGPL-3.0)<br/>Fact/Intent 黒板<br/>OODA 推論ループ<br/>状態空間探索"]
        A["ARTEX (AGPL-3.0)<br/>デュアルグラフ<br/>Planner 単一意図<br/>Todo と承認ゲート"]
        P["PentAGI (MIT)<br/>専門ロール委任<br/>LLM ルータ抽象<br/>隔離実行と記憶"]
    end

    subgraph CORE["ARIA-X コア層"]
        ST["統合状態層<br/>store/ (SQLite)<br/>15 表 WAL 永続化<br/>探索・資産グラフ"]
        OR["統合制御層<br/>engine/ ループ<br/>4次元予算と Todo<br/>排他ロックと再開"]
        EX["制御実行層<br/>agents · tools · llm<br/>31 ツールと隔離<br/>Scope + DNS 固定"]
    end

    OUT["再現可能な成果物<br/>report · server · web<br/>証拠付きレポート<br/>監査 + SSE 画面"]

    C --> ST
    C --> OR
    A --> ST
    A --> OR
    P --> EX
    ST --> OUT
    OR --> OUT
    EX --> OUT
```

## 主な機能（v0.7.0）

- **デュアルグラフによる状態管理**：探索ノード・エッジと資産・アンカーを SQLite に保存し、事実・仮説・発見事項を追跡します。
- **実行予算に基づく自律的な探索**：`bootstrap → reason → dispatch → explore → persist → report` の処理を、時間・モデル呼び出し・トークン・ツール呼び出しなどの予算と空転検出で制御します。
- **役割別マルチエージェント構成**：Planner、Bootstrap、Worker、Reporter と、`researcher` / `coder` / `adviser` / `memorist` の専門エージェントを分離します。
- **31 種類の内蔵ツール**：ファイル・ターミナル操作、HTTP/DNS/TCP/TLS 検証、ブラックボード・資産管理、検索、専門エージェントへの委任、目標検証などを提供します。
- **AD 探索・Loot パイプライン・多段攻撃チェーン（v0.5.0–v0.6.0）**：`ad_scan`（SMB/LDAP/Kerberos）による CIDR 単位の fail-closed 認可、`import_impacket` のオフライン取り込み、三重ゲート付き `credential_test`、高精度資格情報パターンの自動 Loot 通知（値は永続化しない）、多段攻撃チェーン合成、および Prompt Injection マーカー検出（`safety.injection_markers`）を備えます。
- **スキャン取り込み（v0.4.0）**：`import_scan` は nmap / nuclei / ffuf の構造化出力を資産・低信頼度の発見・要約ファクトとして取り込みます。スキャン自体はサンドボックス内の成熟ツールが担い、このツール自体はネットワーク通信を行いません。
- **ステートフル HTTP セッション（v0.4.0–v0.4.1）**：`http_request` と `web_probe` は名前付き Cookie セッション（値は終始マスク、二アカウントの権限差分テスト）、ソフト 404 正規化、`follow_redirects` の初ホップ制御、スコープ外リダイレクトの証拠保全に対応します。
- **対話型 PTY セッション（v0.1.1 で追加）**：`session_open`、`session_send`、`session_read`、`session_close`、`session_list` により、対話が必要なターミナルプログラムを隔離されたローカル実験環境で扱えます。セッションの開始と入力送信は高リスク操作であり、Scope・コマンドポリシー・承認ゲートの対象です。同時セッション数は実行ごとに最大 4 件で、アイドル時の清掃処理も備えます。
- **統合された実行制御**：対象 Scope のホワイトリスト（HTTP リダイレクトの各ホップ再検証、ターミナル CIDR／範囲チェックに加え、`safety.allow_public_targets = false` の場合は名前解決できないホストも拒否）、作業ディレクトリの制限、`local` / `docker` / `mock` サンドボックス、および `auto` / `ask` / `deny` の承認ポリシーを備えます。
- **ローカル Web コンソール（v0.7.0 全面刷新）**：標準では `127.0.0.1:8787` にバインドし、外部 CDN ゼロでライト／ダーク両テーマの 3 カラム UI、SSE ライブ指揮ドロワー、カバレッジ＆攻撃チェーン画面、直ズーム探索グラフ、左サイドバーの「Import AI」モデル設定を提供します。ブラウザ言語から `English` / `简体中文` / `日本語` を自動判定し、左下コントロールで切替可能です（表示ラベルのみ切替、レポート本文は維持）。
- **複数 LLM Provider**：OpenAI 互換 API、Anthropic、Ollama、Mock、Scenario に対応します。
- **証拠に基づく成果物**：SQLite、JSONL イベント・監査記録に加えて、`report.md`、`report.html`、`findings.json` を出力します。`aria_x.report.render` は明示的な `en` / `zh-CN` / `ja` テンプレートに対応しつつ、既存の CLI / Demo 入口では既定で英語の固定見出しを使用します。

## アーキテクチャ

<p align="center">
  <img src="assets/architecture.svg" alt="ARIA-X のアーキテクチャ" width="100%">
</p>

```mermaid
flowchart LR
    BOOT["bootstrap<br/>初期事実収集"]
    RSN["reason<br/>Intent 生成"]
    DSP["dispatch<br/>並列タスク起動"]
    WRK["worker<br/>制御ツール検証"]
    PST["persist<br/>状態・証拠保存"]
    RPT["report<br/>レポート出力"]

    BOOT --> RSN
    RSN --> DSP
    DSP --> WRK
    WRK --> PST
    PST -->|"次ラウンド"| RSN
    PST -->|"完了 / 上限"| RPT
```

予算・タイムアウト・アイドル判定が次ラウンドか収束かを決め、`persist` で JSONL イベントと監査記録も書き出します。

ツール実行は ToolRegistry に集約され、対象範囲の確認、リスクに応じた承認、監査が行われます。詳しくは [アーキテクチャ](docs/ARCHITECTURE.md) と [安全モデル](docs/SECURITY.md) を参照してください。

## クイックスタート

**必要環境**：CPython 3.11 以上。通常のローカル実行では `pip install` は不要です。Docker サンドボックスを使用する場合のみ、別途コンテナ実行環境が必要です。

```bash
git clone https://github.com/01NGVI-QINGYI/ARIA-X.git
cd ARIA-X

# バージョン確認
./aria-x --version

# API キー不要・ネットワーク接続不要のローカルデモ
./aria-x demo

# 環境とテストの確認
bash scripts/verify.sh
```

`./aria-x demo` は `127.0.0.1` の一時ポートで教育用の模擬ターゲットを起動し、決定論的なデモポリシーで検証からレポート生成まで実行します。

```bash
./aria-x demo --serve     # デモ終了後にローカルコンソールを起動
./aria-x demo --quiet     # 最終結果を簡潔に表示
./aria-x init             # configs/aria-x.toml を生成
./aria-x doctor           # ローカル環境を診断
./aria-x tools            # 内蔵ツール一覧
```

実験設定を変更する場合は、`configs/aria-x.toml` で対象とモデルを明示してください。**`scope.authorized = true` と空でない `scope.targets` が必須**です。これらは技術的な起動条件であり、第三者システムのテストを許可するものではありません。

```toml
[scope]
authorized = true
targets = ["127.0.0.1"]

[llm]
provider = "openai"
model = "deepseek-flash"
base_url = "https://api.deepseek.com/v1"
```

```bash
export ARIA_X_API_KEY="your-api-key"
./aria-x doctor --llm

# 設定済みのローカル実験対象でのみ実行
./aria-x -c configs/aria-x.toml run --goal "ローカル実験環境の設定を検証し、証拠と報告を作成する"

./aria-x projects
./aria-x graph
./aria-x report
# 実際の RUN_ID / PROJECT_ID を設定してから実行
./aria-x report "$RUN_ID"
./aria-x report --project-id "$PROJECT_ID"
./aria-x export -o out.json

# Web コンソール
export ARIA_X_AUTH_TOKEN="$(python3 -c 'import secrets; print(secrets.token_hex(16))')"
./aria-x serve --open
```

> `aria-x report` は SQLite を読み取り専用で参照し（空 DB は初期化しません）、ディレクトリとメタデータの帰属を検証します。旧アーカイブ形式との互換仕様は [CHANGELOG.md](CHANGELOG.md) を参照してください。

## コンソールの画面

v0.7.0 で全面刷新されたローカル Web コンソールは、ライト／ダーク両テーマと 3 言語自動判定（`en` / `zh-CN` / `ja`）を備えています。以下の画面は隔離されたローカル実験環境の合成データ（`10.10.0.0/28`、`*.lab.test`）から取得しています。

**1. 概要ワークスペース（ライトテーマ）** — 3 カラム固定レイアウト、左サイドバーの Import AI、実行制御・再開、予算バー、右側のリアルタイム SSE 指揮ドロワー：

<p align="center">
  <img src="assets/console-overview.png" alt="ARIA-X v0.7.0 コンソール概要（ライトテーマ）" width="100%">
</p>

**2. 探索グラフ（ダークテーマ）** — 拡大フォントの階層カード、ホイール直ズーム＆ドラッグ移動、クリック時の系統ハイライトとノード詳細インスペクタ：

<p align="center">
  <img src="assets/console-graph.png" alt="ARIA-X v0.7.0 探索グラフ（ダークテーマ）" width="100%">
</p>

**3. カバレッジ＆攻撃チェーン画面** — 資産探索カバレッジ率リング、未探索資産優先リスト、グラフへ移動できる多段攻撃チェーン：

<p align="center">
  <img src="assets/console-coverage.png" alt="ARIA-X v0.7.0 カバレッジ＆攻撃チェーン画面" width="100%">
</p>

**4. 検出結果と証拠アンカー** — 深刻度別の検出一覧、CVSS／信頼度、グラフ上の位置確認リンク：

<p align="center">
  <img src="assets/console-findings.png" alt="ARIA-X v0.7.0 検出結果画面" width="100%">
</p>

**5. Import AI モデル設定モーダル** — DeepSeek / GLM / MiniMax / Kimi / Qwen / OpenAI / Anthropic / Ollama / Mock プリセットとメモリ保持 API キー管理：

<p align="center">
  <img src="assets/console-ai-import.png" alt="ARIA-X v0.7.0 Import AI モーダル" width="100%">
</p>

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
| [docs/TOOLS.md](docs/TOOLS.md) | 31 ツールの仕様とリスク |
| [docs/SECURITY.md](docs/SECURITY.md) | 技術的な安全制御と制限 |
| [docs/DEPLOYMENT.md](docs/DEPLOYMENT.md) | 導入と実行環境 |
| [docs/ROADMAP.md](docs/ROADMAP.md) | 実装済み機能と今後の予定 |
| [CHANGELOG.md](CHANGELOG.md) | v0.7.0 までの変更履歴（Web コンソール刷新・AD 連携・多段攻撃チェーン・セキュリティ強化など） |

## ライセンスと謝辞

ARIA-X は **AGPL-3.0-or-later** で公開されています。詳細は [LICENSE](LICENSE)、[NOTICE.md](NOTICE.md)、[THIRD_PARTY.md](THIRD_PARTY.md) を参照してください。ライセンス上の義務とプロジェクトの利用方針は区別して確認してください。

---

<p align="center">
  <sub>ARIA-X v0.7.0 · AGPL-3.0-or-later · 01NGVI-QINGYI · ローカルの隔離環境での学習・研究向け</sub>
</p>
