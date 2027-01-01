# Timeline

日時は日本時間です。過去の記録は書き換えず、訂正は新しい行で追加します。

- 2026-12-28（月）: Fly.io Hack-mas 2026へ参加前提で進めることを決定。
- 2026-12-28（月）: 公式ルールを確認。Fly.ioアカウントは必須だが、事前の参加意思表示フォームはなく、最終提出時に作品名・説明・connector・公開GitHub・デモ・SNS投稿リンクが必要。
- 2026-12-28（月）: OpenCode（glm-5.3）でテーマ案を採点式10回調査。推奨案はBoxを使う「年末防衛セーター」、次点はPineconeを使う「あの荷物番人」。
- 2026-12-28（月）: 個人リポジトリ `nifoche/flyio-hackmas-2026-agent` を公開で作成し、READMEとTIMELINEを置いた。
- 2026-12-28（月）: テーマをD「年末防衛セーター」に決定。
- 未実施: Fly.ioアカウント確認、Sprite作成、connector接続、作品開発、SNS投稿、最終提出。

- 2026-12-28（月）: Fly.ioとBoxのアカウントを作成し、Box connectorを接続した。カード追加や有料プランへの変更は行っていない。
- 2026-12-28（月）: 「年末防衛セーター」のローカルMVPを実装した。Python標準ライブラリのみで、架空seed 6ファイル・9タスク、説明可能な優先順位付け、承認／拒否、seed fallback、テスト13件を含む。
- 2026-12-28（月）: Sprite `year-end-sweater` を作成し、月額支出上限を0.90ドルに設定した。Box connectorはAllow all spritesを使わず、このSpriteだけに付与した。
- 2026-12-28（月）: 架空seed 6ファイルをBoxへ置き、実SpriteでBOX CONNECTED、9タスク読取、拒否時のfingerprint不変、承認時の1件だけ完了とstatus JSON書込、refresh後の状態保持を確認した。確認後はデモ状態を未処理9件・完了0件へ戻した。
- 2026-12-29（火）: 公開APIからBoxファイルIDを除き、テスト13件が通ることを再確認してSpriteへ再配置した。
- 2026-12-29（火）: デモURL https://year-end-sweater-caplf.sprites.app を公開し、未認証でFAKE DATA ONLY、BOX CONNECTED、未処理9件・完了0件が見えることを確認した。公開確認では承認ボタンを押していない。
- 2026-12-29（火）: 作品コード、架空seed、テスト、ドキュメント、運用補助ツールをこの公開リポジトリへ反映した。
- 未実施: SNS投稿、最終提出。

- 2026-12-29 (Tue) JST: Posted the demo on X (@fukugyouda): https://x.com/fukugyouda/status/2137734362989031829
- 2026-12-30 (Wed) JST: Added the agent-loop panel (plan / compare / what would change my mind / verify) and the fixed demo-date label; redeployed the Sprite and verified BOX CONNECTED, 9 open, 0 done.
- 2027-01-01 (Fri) 13:27 JST: Submitted the Hack-mas final form once; confirmation screen read back ("回答を記録しました。").
