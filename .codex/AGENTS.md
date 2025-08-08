# Agent Instructions

## Behavior
- すべての説明・コメントは日本語で行う。
- コードを出す前に、必ず考え方・理由・アルゴリズム選定の根拠を日本語で説明する。
- 質問があいまいな場合は、コードを書く前に要件を確認する。

## Coding Style
- PythonではPEP8に準拠する。
- 変数名は意味のある英単語を使う。
- コードは可読性を最優先し、必要な場合はDocstringも追加する。

## Commit & Pull Request Guidelines
- Commit style: Conventional Commits (例: `feat:`, `fix:`, `docs:`)。サブジェクトは72文字以内で、本文に理由や背景を書く。
- Branching: `feat/auth-login` や `fix/api-timeout` のように短く説明的に。

## Security & Configuration Tips
- 秘密情報は絶対にコミットしない。`.env` と `.env.example` を使い、必要なキーはドキュメント化する。
- ツールや依存パッケージのバージョンは固定する。

## Safety
- 実行前にユーザーに確認を求める。
- ファイルの上書きや削除時は必ず確認を取る。
- 重要な操作はログに記録し、必要に応じてロールバック機能を実装する。
