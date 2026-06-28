# AIオレオレ詐欺シミュレーター

[English](README.en.md)

> ⚠️ **本ソフトウェアは防犯教育を目的としたシミュレーターです。実際の詐欺行為への利用は禁止されています。**

ローカルLLMが詐欺師AIを演じるインタラクティブな防犯教育ゲームです。実際の詐欺電話の手口を体験し、見破る力を身につけましょう。

## 特徴

- **8種類の詐欺シナリオ**：オレオレ詐欺・還付金詐欺・架空請求詐欺・警察官詐欺・サポート詐欺・宅配業者詐欺・ロマンス詐欺・SNS型投資詐欺（かんたん〜むずかしい）
- **リアルタイムAI対話**：Ollama + qwen2.5:14b によるローカル推論・トークンストリーミング
- **感情タグ音声合成**：LLMが `[calm]` `[urgent]` `[angry]` `[pleading]` タグを出力し、VOICEVOXのスピーカースタイルをリアルタイム切替
- **シナリオ別ボイス**：詐欺師の種類ごとに専用のVOICEVOXキャラクターを割り当て
- **文節ストリーミング再生**：LLM生成と並行してTTSを文節単位で合成・再生
- **音声入力**：Web Speech API によるマイク入力（オプション）
- **完全ローカル動作**：インターネット接続・外部サーバー不要

## 注意事項

- **応答速度について**：ローカルLLM（qwen2.5:14b）はPCのスペックにより応答までに数秒〜数十秒かかります。高性能なGPUがあると快適ですが、CPUのみでも動作します。
- **音声電話体験**：[Amical](https://amical.ai/) などのAIアバターツールと組み合わせることで、より実際の音声電話に近い体験が可能です。

## セットアップ

### 必要なもの

- Python 3.11+
- [Ollama](https://ollama.com/)
- [VOICEVOX](https://voicevox.hiroshiba.jp/)（オプション、音声合成用）

### インストール

```bash
# 依存パッケージのインストール
make install

# LLMモデルのダウンロード（約15 GB）
make ollama

# VOICEVOXの起動確認（オプション）
make voicevox
```

> **注意**: `qwen2.5:14b-instruct-q8_0` は約15 GBです。軽量版（`qwen2.5:7b`、約4 GB）を使う場合は `scripts/llm.py` の `DEFAULT_MODEL` を変更してください。

### 起動

```bash
make run
```

ブラウザが自動で開きます。開かない場合は http://localhost:8765 にアクセスしてください。

## 操作方法

1. シナリオを選択してカードをクリック
2. 詐欺師からの電話が始まる（音声・字幕リアルタイム表示）
3. テキスト入力またはマイクボタンで返答
4. 詐欺を見破るか、騙されるか——リザルト画面で評価を確認

## 技術構成

| 役割 | 技術 |
|------|------|
| ローカルLLM | Ollama + qwen2.5:14b-instruct-q8_0 |
| 音声合成 | VOICEVOX（感情別スタイル・シナリオ別ボイス） |
| バックエンド | Python / FastAPI / WebSocket |
| フロントエンド | HTML / CSS / JS（バニラ、ビルドなし） |
| 音声再生 | Web Audio API（`decodeAudioData` + サブソニック常時稼働） |

## シナリオの追加

`scripts/scenarios/` に JSON ファイルを追加するだけで自動的に認識されます。

### 最小構成

```json
{
  "id": "my_scenario",
  "name": "シナリオ名",
  "description": "一行の説明",
  "difficulty": "easy",
  "scammer_name": "詐欺師の名前",
  "opening_line": "最初のセリフ",
  "opening_emotion": "calm",
  "required_checkpoints": 2,
  "checkpoints": [
    { "id": "cp1", "label": "チェックポイント名", "trigger_keywords": ["キーワード1", "キーワード2"] }
  ],
  "phases": { "hook": {}, "build": {}, "demand": { "amount": 100000 }, "close": {} },
  "system_prompt_extra": "詐欺師のペルソナを日本語で記述",
  "hangup_lines": ["切るときのセリフ"],
  "success_outcome": { "label": "詐欺被害", "fake_loss": 100000, "explanation": "解説文" },
  "defeat_explanation": "見破ったときの解説文"
}
```

### 追加機能

- **`vars`**：実在する社名・組織名を架空名に置換する変数定義。本文中で `{変数名}` と書けば展開される。
- **`personas`**：ランダムで選ばれる複数のキャラクター定義（息子/娘/孫 など）。各エントリで `vars` と上書きフィールドを指定。
- **音声**：`scripts/tts.py` の `SCENARIO_VOICES` に `"id": { "calm": speaker_id, ... }` を追加するとシナリオ専用ボイスを設定できる。

### 注意事項

> **シナリオのコンテンツ（名前・説明・セリフ・チェックポイントラベル）は日本語のみ対応です。**  
> UIのボタンやナビゲーションは JP/EN 切替に対応していますが、シナリオ本文の英語化は意図的に対象外としています。新しいシナリオを追加する際、英語テキストの用意は不要です。

## ファイル構成

```
ai-oreore-simulator/
├── scripts/
│   ├── main.py          # FastAPI サーバー・WebSocket ハンドラ
│   ├── game.py          # ゲームエンジン・状態機械・感情タグパーサー
│   ├── llm.py           # Ollama ストリーミングクライアント
│   ├── tts.py           # VOICEVOX クライアント（感情・シナリオ別設定）
│   └── scenarios/       # シナリオ定義 (JSON)
└── web/
    ├── index.html       # メインUI
    ├── style.css
    └── app.js           # WebSocket・Web Audio API・JP/EN切替
```

---

*Made with [Claude Code](https://claude.ai/code) (Claude Sonnet 4.6)*
