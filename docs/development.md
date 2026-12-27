# 開発・テスト

## ドライバーの変更

通常のMMLコンパイルは同梱の `driver.pce` を利用します。これは空のROMテンプレートで、単体で曲を再生するファイルではありません。

`driver.asm` を変更した場合は、PCEAS 3.21（互換アセンブラー）で次のようにビルドします。

```shell
python tools/generate_player_font.py
pceas -raw driver.asm
pceas -raw player.asm
```

バンク0の8 KiBの `driver.pce` と、画面用バンクを含む16 KiBの `player.pce` が生成されます。
両方ともコンパイラ用のROMテンプレートです。
`player.asm` は `driver.asm` を参照しているため、演奏ドライバーを変更した場合は両方を再ビルドします。
`player_font.inc` は自作の8×8フォントから生成したタイルデータです。
アセンブラーそのものは付属しません。

## サンプルとテスト

Windowsでは `build-demo.bat` でテスト用GWIを一括コンパイルし、PCMの合成テスト音を生成してPythonテストを実行できます。
自動再生の回帰テストに使うため、PCEは `--auto-start` を指定して作成します。

その他の環境や個別テストでは、次のコマンドを使用します。

```shell
python gwi2pce.py tests/test-six.gwi -o output/test-six --auto-start
python tests/make_pcm_fixture.py
python gwi2pce.py output/pcm-probe/test-pcm.gwi --auto-start
python gwi2pce.py output/pcm-probe/test-mixed.gwi --auto-start
python -m unittest -v tests.test_gwi2pce
```

必要に応じてlibgme対応のFFmpegでHESをWAVに変換すると、音程・パン・無音区間のオーディオテストも実行されます。

```shell
ffmpeg -f libgme -track_index 0 -i output/test-six.hes -t 8 -c:a pcm_s16le output/test-six.wav
python -m unittest -v tests.test_gwi2pce
```

PCMのテスト音はプログラムで合成する短い正弦波で、外部の楽曲・録音は使用していません。

## mml2vgmを用いた比較

オプションの検証方法です。mml2vgmのコマンドライン版（mvcx64.exeなど）で、同じテスト用GWIからVGMを作成してください。
次に、生成したCSVとVGMの発音区間を比較します。

```shell
python tests/compare_vgm.py output/test-six.csv output/reference-six.vgm
```

周波数周期、音量、左右パン、ノイズ状態、発音・消音時刻を比較します。
テンポ一定の長い曲ではVGMの待機サンプル丸めによる累積差を切り分けるため、必要なら `--clock-grid 140 192` のようにテンポとClockCountを指定できます。これはVGM実時刻との比較とは異なります。
VGMはコンパイラのテスト基準であり、ROM生成には使用しません。

## Mesenでの実行検証

Mesenのネイティブコア（MesenCore.dllまたはMesenCore.so）を利用できる環境では、PCEの実行時PSG書き込みを観測できます。

```shell
python tests/test_rom.py "path/to/MesenCore.dll"
python tests/make_trace_test.py output/test-six.csv output/test-six.lua
python tests/test_rom.py "path/to/MesenCore.dll" --rom output/test-six.pce --script output/test-six.lua
```

出力先の独立したテスト設定を利用します。
テスト終了時に `ROM_PASS` と表示されれば成功です。
PCEプレイヤーの画面用タイル、経過時間、終了時の時計停止、繰り上がりも検証できます。

```shell
python tests/test_rom.py "path/to/MesenCore.dll" --rom output/test-six.pce --script tests/test-player.lua
python tests/test_rom.py "path/to/MesenCore.dll" --rom output/test-loop.pce --script tests/test-player-clock.lua
python gwi2pce.py tests/test-six.gwi -o output/test-six-manual
python tests/test_rom.py "path/to/MesenCore.dll" --rom output/test-six-manual.pce --script tests/test-player-controls.lua
python tests/test_rom.py "path/to/MesenCore.dll" --rom output/pcm-probe/test-pcm.pce --script tests/test-player-pcm-pause.lua
```
PCM用の合成テストは、生成されたDDAサンプルの全数とタイマー間隔を別に検証できます。

```shell
python tests/make_pcm_trace_test.py output/pcm-probe/test-pcm.pce output/pcm-probe/check-pcm.lua
python tests/test_rom.py "path/to/MesenCore.dll" --rom output/pcm-probe/test-pcm.pce --script output/pcm-probe/check-pcm.lua
```
libgmeとMesenでは高速タイマー時の再生周波数に差が見られる場合があります。

生成物は `output/` に作成されます。ソース管理には含めません。
