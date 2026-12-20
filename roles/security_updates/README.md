# security_updates

## Overview 概要
- 対象ホストのセキュリティ更新が必要なパッケージとそのバージョンの一覧を作成して制御ノードに保存し、その一覧に記載したバージョンにパッケージを更新する。
- 一覧の作成には、ロールに同梱した Python スクリプトを使う。deploy で対象ホストの `/usr/local/libexec/security_updates/list-security-updates` に配布し、collect のたびに対象ホスト上で実行する。collect は最初に deploy を実行するので、collect だけを実行してもスクリプトは配布される。スクリプトは apt / dnf の Python バインディングでセキュリティ更新の対象を判定し、パッケージ名とバージョンを1行に1つずつ出力する。
- 扱わない範囲: OS の再起動と再起動要否の判定、セキュリティ以外の更新、リポジトリの固定（スナップショット）、更新の取り消し（ダウングレード）、複数ホストの一覧の集約。
- 作成日: 2026-12-18

## Requirements 要件

制御ノードと、検証環境などに対しての動作実績として記載する。
バージョンは、すべて ansible-core の番号で記載している。

- 制御ノード
  - 動作実績: Ubuntu 24.04、Python 3.13。
  - ansible-core 2.22.1 で動作を確認。2.15 以上を想定しているが、それ以外のバージョンでは未確認。
  - 追加の Python ライブラリやコレクションは不要（`ansible.builtin` のモジュールだけを使う）。
  - 一覧の収集時刻の取得に GNU coreutils の `date --iso-8601=seconds` を使う。Linux 以外の制御ノード（macOS など）では動かない。
- 対象ホストの前提条件
  - OS とバージョン
    - 動作実績: Ubuntu 24.04（apt）。
    - 対応を想定しているが未確認: 他の Debian / Ubuntu、RHEL 8・9 系（Rocky Linux、AlmaLinux など。dnf4）。
    - 対象外: dnf5 の環境（Fedora 41 以降）、yum の環境。deploy の前提条件の確認で停止する（collect も最初に deploy を実行するので同様）。apply は前提条件を確認しないので、対象外の環境では何もしない。
  - Python
    - Ansible が検出した Python（`ansible_facts['python']['executable']`）で一覧生成スクリプトを実行する。この Python から apt / dnf のバインディングが読み込める必要がある。
    - Debian 系は python3-apt（通常は導入済み）、RHEL 8 は `/usr/libexec/platform-python`、RHEL 9 は `/usr/bin/python3` の python3-dnf を使う。
  - become（sudo）が必要。スクリプトの配置、パッケージ情報の更新、パッケージの更新、RHEL 系でのスクリプト実行を root で行う。
  - ネットワーク: 制御ノードから対象ホストへの SSH、対象ホストからパッケージリポジトリへの到達性。
  - RHEL 系は、リポジトリが updateinfo メタデータを提供している必要がある（`dnf updateinfo summary` で確認できる）。

## Variables 変数

### defaults/main.yaml（上書きを想定する変数）

- `security_updates_script_dir`
  - デフォルト値: `/usr/local/libexec/security_updates`
  - 必須: いいえ
  - 説明: 一覧生成スクリプトの配置先（対象ホスト）。deploy と collect で使う。
- `security_updates_package_list_dir`
  - デフォルト値: `{{ playbook_dir }}/package_lists/security_updates`
  - 必須: いいえ
  - 説明: パッケージ一覧の保存先（制御ノード）。`security_updates_package_list_file` のデフォルト値に使う。
- `security_updates_package_list_file`
  - デフォルト値: `{{ security_updates_package_list_dir }}/{{ inventory_hostname }}.txt`
  - 必須: いいえ
  - 説明: パッケージ一覧のファイル（制御ノード）。collect はこのファイルに書き、apply はこのファイルを読む。
  - collect で使うときは、ホストごとに別のファイルになるようにする。group_vars などで全ホストに同じファイルを指定すると、collect で全ホストが同じファイルに書き込み、最後のホストの一覧だけが残る。
  - 全ホストに同じ一覧を適用したい場合は、apply の playbook の `vars` でだけ指定する。

### パッケージ一覧の形式

1行に1つずつ、apt / dnf にそのまま渡せる形でパッケージとバージョンを書いたテキストファイルである。
先頭に、いつどのホストで収集した一覧かをコメントで記載する。

- Debian / Ubuntu: `パッケージ名=バージョン`。外部アーキテクチャのパッケージは `パッケージ名:アーキテクチャ=バージョン`。
- RHEL 系: NEVRA（`名前-[エポック:]バージョン-リリース.アーキテクチャ`）。エポックは 0 でないときだけ付く。複数のアーキテクチャが入っているパッケージはアーキテクチャごとに1行。

```text
# host: web01
# distribution: Ubuntu 24.04
# package_manager: apt
# collected_at: 2026-12-20T07:43:00+09:00
# format: name[:arch]=version
git-lfs=3.4.1-1ubuntu0.5
libexpat1=2.6.1-2ubuntu0.9
# libexpat1-dev=2.6.1-2ubuntu0.9    ← この行は適用しない
```

- 空行と `#` で始まる行は apply で無視するので、更新したくないパッケージは行をコメントアウトすれば除外できる。
- ただし、適用するパッケージが除外したパッケージの同じバージョンを依存関係で要求している場合は、除外したパッケージも一緒に更新される（上の例では、libexpat1 の更新に伴って libexpat1-dev も更新される）。
- `collected_at` は制御ノードの時刻である。

### vars/main.yaml（ロール内部の定数。上書きは想定しない）

- `__security_updates_supported`
  - 値: `{Debian: apt, RedHat: dnf}`
  - 説明: 対応する OS ファミリと、そのファミリで必須のパッケージマネージャー。
- `__security_updates_script_src`
  - 値: `{Debian: list_security_apt.py, RedHat: list_security_dnf.py}`
  - 説明: OS ファミリごとに配布する `files/` 配下のスクリプト。
- `__security_updates_spec_format`
  - 値: `{Debian: "name[:arch]=version", RedHat: "name-[epoch:]version-release.arch"}`
  - 説明: パッケージ一覧の各行の書式。一覧の先頭のコメント（`format:`）に記載する。
- `__security_updates_script_name`
  - 値: `list-security-updates`
  - 説明: 対象ホストに配置するときの共通のファイル名。
- `__security_updates_script_path`
  - 値: `{{ security_updates_script_dir }}/{{ __security_updates_script_name }}`
  - 説明: 配置したスクリプトのフルパス。

このロールはパスワードなどの秘密情報を扱わない。追加する場合は Ansible Vault を使うこと。

## Dependencies 依存関係

- 他のロールへの依存: なし（`meta/main.yaml` の `dependencies` は空）。
- 必要なコレクション: なし。`requirements.yml` は不要。

## Playbook の例(Example Playbook)

処理ごとに入口が分かれており、独立した playbook から `include_role` の `tasks_from` で呼び出す。
`tasks/main.yaml` はないので、`tasks_from` を付けずに呼び出すとエラーにはならず、何も実行されない。

- 配布: `tasks_from: deploy`
  - 前提条件を確認し、一覧生成スクリプトを対象ホストに配置する。
- 収集: `tasks_from: collect/main`
  - 最初に deploy を実行し、スクリプトを実行して、パッケージ一覧を制御ノードに保存する。
- 適用: `tasks_from: apply/main`
  - 一覧に記載したバージョンにパッケージを更新する。パッケージ情報は更新せず、collect 時点のパッケージ情報を使う。
  - OS ファミリの判定にファクトを使うので、playbook では `gather_facts: true` にする。

### 最小構成の例

```yaml
# security_updates_collect.yaml
- name: セキュリティ更新の対象を収集
  hosts: all
  gather_facts: true
  tasks:
    - name: セキュリティ更新の対象を収集
      ansible.builtin.include_role:
        name: security_updates
        tasks_from: collect/main
```

配布用と適用用の playbook は、`tasks_from` をそれぞれ `deploy`、`apply/main` に変えて同じ形で作る（同梱の `security_updates_deploy.yaml`、`security_updates_apply.yaml` を参照）。
collect が deploy を含むので、配布用の playbook はスクリプトの配布や更新だけを行いたい場合に使う。

運用の流れの例:

```bash
ansible-playbook security_updates_collect.yaml -l staging
# package_lists/security_updates/<ホスト名>.txt を確認し、不要な行をコメントアウトする
ansible-playbook security_updates_apply.yaml   -l staging
# 検証環境で動作を確認したあと、本番環境で同じ手順を行う
ansible-playbook security_updates_collect.yaml -l production
ansible-playbook security_updates_apply.yaml   -l production
```

### 主な変数を上書きする例

```yaml
- name: セキュリティ更新を適用
  hosts: production
  gather_facts: true
  tasks:
    - name: セキュリティ更新を適用
      ansible.builtin.include_role:
        name: security_updates
        tasks_from: apply/main
```

一覧はディストリビューションやバージョンごとにバージョンが異なるので、共通の一覧は同じディストリビューション・バージョンのホストにだけ適用する。

## その他記載すべき内容

### タグ
ロール内ではタグを定義していない。必要に応じて playbook 側で付ける。

### ハンドラ
なし。

### べき等性・副作用
- deploy
  - 対象ホストに一覧生成スクリプトを root 所有で常設する（`/usr/local/libexec/security_updates/list-security-updates`）。ロールには削除の処理がないので、不要になったら手動で削除する。
- collect
  - 最初に deploy を実行するので、deploy と同じ副作用がある。ロールのスクリプトが変わっていれば、対象ホストのスクリプトも更新される。
  - 対象ホストのパッケージ情報（apt のパッケージリスト、dnf のメタデータ）を毎回更新する。
  - 制御ノードのパッケージ一覧を毎回上書きする。以前の一覧や、コメントアウトなどの手作業による編集は失われる。残したい場合は、別の場所にコピーしてから collect を実行する。
- apply
  - パッケージ情報は更新しない。collect 時点のパッケージ情報のまま更新する。
  - パッケージを一覧に記載したバージョンに更新する。ロールにはダウングレードの手段がないので、元に戻すことはできない。
  - パッケージのインストールスクリプトや needrestart により、更新したパッケージに関係するサービスが再起動されることがある。sshd やネットワーク関連のパッケージでは、通信が一時的に切断されることがある。
  - OS は再起動しない。カーネルや glibc などの更新は、再起動するまで反映されない。
  - 指定したパッケージが新しい依存関係を必要とする場合は、依存するパッケージも一緒にインストール・更新される。
  - インストールされていないパッケージは、一覧に記載されていてもインストールしない。
    (collect の後にパッケージが削除・置き換えされた場合や、共通の一覧を構成の異なる複数のホストに適用した場合に、このようなパッケージが一覧に含まれる)
  - 一覧のバージョンがすでにインストールされていれば変更はない（2回目の実行は changed=0）。一覧にバージョンを記載しているので、collect の後にパッケージ情報が更新されて新しいバージョンが出ても、一覧を超えるバージョンには上がらない。
  - 一覧のバージョンがインストール済みのバージョンより古い場合（ほかの手段ですでに新しいバージョンに更新されている場合など）は、ダウングレードしないで失敗する。
  - 一覧のバージョンが参照しているパッケージ情報にない場合は失敗する（「既知の制約・注意点」を参照）。

### check mode / diff mode への対応状況
- deploy: 対応。`--check --diff` で配置するスクリプトの差分を確認できる。
- collect: 一覧生成スクリプトは check mode でも実行する（読み取りだけで、対象ホストを変更しない）。ただし、制御ノードへの一覧の保存は check mode では行われない。また、check mode では先頭の deploy がスクリプトを配置しないので、まだスクリプトがないホストでは失敗する。
- apply: 対応。check mode では更新するかどうかの判定だけを行い、パッケージは更新しない。

### テスト方法
Molecule のシナリオは未整備。現時点の確認は次の手動テストのみ（2026-12-20、Ubuntu 24.04、ansible-core 2.22.1）。

- `ansible-lint`（production プロファイル）で警告なし。
- deploy、collect、apply を実ホストで実行し、次を確認した。
  - スクリプトがないホストで collect だけを実行すると、スクリプトが配布されてから一覧が作成される。
  - 一覧が `<inventory_hostname>.txt` に、先頭のコメントとパッケージ名順の「パッケージ名=バージョン」の形で保存される。
  - 一覧に記載したパッケージが記載したバージョンに更新され、未インストールのパッケージはインストールされない。
  - コメントアウトしたパッケージは、依存関係で要求されない限り更新されない。
  - apply の実行前後で apt のパッケージリストが更新されない。
  - apply の2回目の実行で変更がない。
  - 一覧のバージョンがインストール済みより古い場合と、パッケージ情報にない場合に、パッケージを変更しないで失敗する。
  - 一覧がない場合に、メッセージを出して停止する。
  - `tasks_from` を付けずに呼び出した場合は、何も実行されない。
- RHEL 系の処理（`list_security_dnf.py`、`collect/redhat.yaml`、`apply/redhat.yaml`）は未実行。

Molecule を整備する場合は `molecule test` で実行できるようにする。

### 既知の制約・注意点
- 一覧のファイル名にはいつの一覧かを含めていない（一覧の先頭のコメントの `collected_at` で確認する）。
- Debian 系のセキュリティ更新の判定は、候補バージョンの配布元が `-security` アーカイブかどうか（またはサイト名に `security` を含むかどうか）で行う。独自のミラーでこの規則に合わない名前を使っている場合は、判定できない。
- 一覧に載るのはインストール済みのパッケージだけで、更新に伴って新しく入る依存パッケージは載らない。
- Ubuntu / Debian の公式アーカイブは、各ポケット（`-security`、`-updates`）に最新のバージョンしか残さない。collect の後に新しいバージョンが公開されてパッケージ情報が更新されると、一覧のバージョンが見つからず apply は失敗する。検証していないバージョンを入れないための動作なので、collect と検証からやり直す。
- apply はパッケージ情報を更新しないが、collect から apply までの間にほかの仕組みでパッケージ情報が更新されることがある。
  - Ubuntu / Debian: apt-daily.timer（unattended-upgrades）が定期的にパッケージリストを更新する。
  - RHEL 系: dnf-makecache.timer が定期的にメタデータを更新する。また、dnf はメタデータの有効期限（`metadata_expire`）が切れていると、パッケージの更新時に自動で取り直す。
- collect から apply までの間が長いと、パッケージ情報に載っている古いバージョンのファイルがリポジトリから削除され、apply でダウンロードに失敗することがある。その場合は collect からやり直す。

### 変更履歴
- 2026-12-18: 初版。
- 2026-12-20: パッケージ一覧にバージョンと収集時の情報（ホスト名、ディストリビューション、収集時刻、書式）を記載するようにした。apply は一覧のバージョンを指定して更新するようにした。collect の保存先を `security_updates_package_list_file` にした。
