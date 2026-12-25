# radicale

## Overview 概要
- Debian 13 に Debian パッケージの Radicale（CalDAV/CardDAV サーバー）を入れ、
  htpasswd（bcrypt）認証、自己署名 TLS、systemd サービスまで構成する。
- 扱わない範囲：証明書をクライアントへ回収して `update-ca-certificates` で登録す
  る作業、DNS（RTX830 の `dns static`）、VPN、ファイアウォール、
  バックアップ（Proxmox の vzdump、rsync）、Radicale 3.9 系を venv で入れる構成、
  カレンダーデータの投入。
- 作成日：2026-12-23

## Requirements 要件

### 制御ノード
- OS：Ubuntu 24.04（作成と検証に使用）
- ansible-core：2.16 以上
  - 検証した組み合わせは次の2つ。
  - Ubuntu 24.04 の apt 版：ansible 9.2.0（ansible-core 2.16.3）、
    community.general 8.3.0、community.crypto 2.17.1
  - PyPI 版：ansible 15.1.0（ansible-core 2.22.1）、community.general 14.1.0、
    community.crypto 3.6.0
- コレクション：
  - community.general 8.3.0 以上（`htpasswd` モジュールの `hash_scheme` を使うため）
  - community.crypto 2.17.1 以上
  - apt 版の ansible には両方とも同梱されているので、追加のインストールは不要。
- Python ライブラリ：制御ノード側で追加は不要

### 対象ホスト
- OS：Debian 13（trixie）。それ以外では前提確認のタスクで止まる
- Radicale：Debian パッケージの 3.5.3 を想定
- Python：Debian 13 標準の python3（3.13）。`python3-apt` が入っていること
  （Debian 標準で入っている）
- 権限：become（root）が必要
- 通信：
  - 制御ノードから SSH で到達できること
  - 対象ホストから Debian の apt リポジトリに到達できること

### 動作実績
- Debian 13 での実行はまだ行っていない。
- Ubuntu 24.04（Radicale 3.1.8）に、
  OS 確認を外して（`radicale_skip_os_check: true`）適用し、
  上の2つの組み合わせで次を確認した。systemd が動かない環境のため、
  サービス操作は外して（`radicale_service_manage: false`）手動で起動した。
  - Radicale が入っていない状態からの初回の適用、2回目の適用で変更が出ないこと、
    check モードと diff モード
  - HTTPS での Web 管理画面（200）、正しいパスワードでの PROPFIND（207）、
    誤ったパスワード（401）、カレンダー作成（201）と予定の書き込み（201）、
    他のユーザーのカレンダーへのアクセス拒否（403）
  - 暗号化したパスワードファイルからのユーザー登録（パスワードに空白を含む場合を
    含む）、ファイルを消したユーザーの `radicale_users_exclusive` による削除、
    `radicale_users_absent` による削除
  - 平文のファイル、使えない文字を含むファイル名、空のファイル、
    ホスト名のディレクトリが無い場合、Vault のパスワードを渡し忘れた場合に、
    理由を表示して止まること
  - `-vvv` を付けて実行しても、パスワードが出力に出ないこと
  - 作った証明書をそのまま信頼済みとして扱えること（curl の `--cacert`、
    `gnutls-cli --x509cafile`）
- ansible-lint の production プロファイルで違反なし。

### バージョン確認方法
#### 現在バージョンの確認方法

```bash
ansible --version                # ansible-core のバージョン、Python のパス、設定ファイルの場所
pip show ansible-core            # pip で入れた場合
pip show ansible                 # コミュニティパッケージ(collection 同梱版)の場合
ansible-galaxy collection list   # 入っている collection とそのバージョン
```

`ansible --version` に表示されるのは ansible-core のバージョン（例：
`ansible [core 2.16.3]`）。ansible パッケージ（例：9.2.0）とは番号の付け方が別。
この README の「ansible-core」はすべて ansible-core の番号。

#### apt 版の Ansible でこのロールが使えるかを確認する方法

apt 版では、ansible パッケージに同梱されたコレクションを使う。次の順に確認する。

1. apt で入っている版を確認する。

```bash
dpkg -l ansible ansible-core | grep ^ii
```

2. 実際に使われるコレクションの版と場所を確認する。
   apt 版の同梱分は `/usr/lib/python3/dist-packages/ansible_collections` にある。
   `~/.ansible/collections` に別の版を入れていると、そちらが優先される。

```bash
ansible-galaxy collection list community.general community.crypto
```

3. そのコレクションが必要とする ansible-core の版を確認する。
   手元の ansible-core がこの範囲に入っていれば使える。

```bash
D=/usr/lib/python3/dist-packages/ansible_collections
grep requires_ansible $D/community/general/meta/runtime.yml \
  $D/community/crypto/meta/runtime.yml
```

4. このロールが使うモジュールとオプションがあるかを確認する。`ansible-doc` は、
   手元で実際に使われるコレクションの説明を表示する。

```bash
for m in community.general.htpasswd community.crypto.openssl_privatekey \
         community.crypto.openssl_csr_pipe community.crypto.x509_certificate; do
  ansible-doc "$m" > /dev/null 2>&1 && echo "OK $m" || echo "NG $m"
done
ansible-doc community.general.htpasswd | grep -c hash_scheme    # 1 以上ならよい
ansible-doc community.crypto.x509_certificate | grep -c selfsigned_not_after
```

apt 版を使っているときに
`ansible-galaxy collection install -r requirements.yaml` を実行すると、
条件を満たす最新版が `~/.ansible/collections` に入り、同梱版より優先される。
最新版は新しい ansible-core を要求することがある（community.general 14 系は 2.19
以上）ので、apt 版ではこのコマンドを実行しない。

## Variables 変数

設定ファイルの各ディレクティブに関しては
<https://radicale.org/v3.html#configuration> を参照。

### defaults/main.yaml（上書きを想定する変数）

必須の変数は無い。ただし、ユーザーごとのパスワードファイル（下の「ユーザーとパス
ワードのファイル」を参照）が1つ以上必要。

- `radicale_encrypted_users_dir`
  - デフォルト：`{{ playbook_dir }}/encrypted_files/radicale`
  - ユーザーごとのパスワードファイルを置く、制御ノード上のディレクトリ。
    この下の `<inventory_hostname>/<ユーザー名>` を読む。相対パスを書いた場合は、
    プレイブックのあるディレクトリからの位置とみなす。`~` も使える
- `radicale_require_encrypted_users`
  - デフォルト：`true`
  - `true` のとき、ansible-vault で暗号化されていないパスワードファイルがあれば止める
- `radicale_users_absent`
  - デフォルト：`[]`
  - htpasswd ファイルから削除するユーザー名のリスト（例：`["olduser"]`）
- `radicale_users_exclusive`
  - デフォルト：`false`
  - `true` にすると、パスワードファイルが無いユーザーを htpasswd ファイルから削除する
- `radicale_listen_hosts`
  - デフォルト：`["0.0.0.0:5232"]`
  - 待ち受けるアドレスとポートのリスト。設定ファイルの `[server]` セクションの
    `hosts` に入る。詳しくは公式ドキュメントの「[server] hosts」の項を参照
- `radicale_server_name`
  - デフォルト：`{{ inventory_hostname }}`
  - クライアントが接続に使うホスト名。自己署名証明書の CN と SAN に入る。
    既定ではインベントリのホスト名がそのまま使われるので、
    インベントリにはクライアントが使う名前（例：`cal.home.arpa`）で登録する
- `radicale_tls_mode`
  - デフォルト：`selfsigned`
  - `selfsigned`：鍵と証明書を作成・維持する
  - `existing`：すでに置いてある鍵と証明書を使う
  - `none`：TLS を使わない（HTTP）
  - 設定ファイルの `[server]` セクションの `ssl` は、`none` のときだけ `False`
    になる。詳しくは公式ドキュメントの「[server] ssl」の項を参照
- `radicale_tls_dir`
  - デフォルト：`/etc/radicale/ssl`
  - 鍵と証明書を置くディレクトリ
- `radicale_tls_cert_path`
  - デフォルト：`{{ radicale_tls_dir }}/cert.pem`
  - 証明書のパス。設定ファイルの `[server]` セクションの `certificate` に入る。
    詳しくは公式ドキュメントの「[server] certificate」の項を参照
- `radicale_tls_key_path`
  - デフォルト：`{{ radicale_tls_dir }}/key.pem`
  - 秘密鍵のパス。設定ファイルの `[server]` セクションの `key` に入る。
    詳しくは公式ドキュメントの「[server] key」の項を参照
- `radicale_tls_subject_alt_names`
  - デフォルト：`["DNS:{{ radicale_server_name }}"]`
  - 証明書の SAN。IP アドレスでも接続するなら `IP:192.168.x.x` を足す
- `radicale_tls_valid_days`
  - デフォルト：`3650`
  - 自己署名証明書の有効日数
- `radicale_tls_curve`
  - デフォルト：`secp256r1`
  - 秘密鍵（ECC）の曲線
- `radicale_storage_folder`
  - デフォルト：`/var/lib/radicale/collections`
  - データの保存先。設定ファイルの `[storage]` セクションの `filesystem_folder`
    に入る。詳しくは公式ドキュメントの「[storage] filesystem_folder」の項を参照
- `radicale_rights_type`
  - デフォルト：`owner_only`
  - 権限の型。`owner_only`、`owner_write`、`authenticated`、
    `from_file` のいずれか。設定ファイルの `[rights]` セクションの `type` に入る。
    詳しくは公式ドキュメントの「[rights] type」の項を参照
- `radicale_web_type`
  - デフォルト：`internal`
  - Web 管理画面の有無。`internal` か `none`。設定ファイルの `[web]` セクション
    の `type` に入る。詳しくは公式ドキュメントの「[web] type」の項を参照
- `radicale_auth_delay`
  - デフォルト：`1`
  - ログインに失敗したときの待ち時間（秒）。設定ファイルの `[auth]` セクションの
    `delay` に入る。詳しくは公式ドキュメントの「[auth] delay」の項を参照
- `radicale_log_level`
  - デフォルト：`info`
  - ログの詳しさ。設定ファイルの `[logging]` セクションの `level` に入る。
    詳しくは公式ドキュメントの「[logging] level」の項を参照
- `radicale_config_extra`
  - デフォルト：`{}`
  - 上記以外の設定を足す、または上書きするための辞書。`{セクション: {キー: 値}}`
    の形で書く。使えるセクションとキーは公式ドキュメントの「Configuration」を参照
- `radicale_service_manage`
  - デフォルト：`true`
  - サービスの有効化・起動・再起動を行うか
- `radicale_verify`
  - デフォルト：`true`
  - 最後に Web 管理画面へ接続して応答を確認するか
- `radicale_verify_url`
  - デフォルト：`https://127.0.0.1:5232/.web/`（TLS なしなら `http://`）
  - 応答確認に使う URL
- `radicale_skip_os_check`
  - デフォルト：`false`
  - OS の確認を省略する。テスト用で、通常は変えない

#### ユーザーとパスワードのファイル

ログインユーザーとそのパスワードは、ユーザーごとに1つずつ作るファイルで渡す。
変数ファイルを別に用意する必要はない。

- 置き場所：`<radicale_encrypted_users_dir>/<inventory_hostname>/<ユーザー名>`
  - 既定では
    `~/ansible/encrypted_files/radicale/<インベントリのホスト名>/<ユーザー名>`
  - サーバーごとにホスト名のディレクトリが分かれるので、サーバーが複数あってもフ
    ァイルの置き場所が重ならない
- ファイル名：ログインに使うユーザー名になる
  - 英数字と `.` `_` `-` だけが使える
  - Linux のユーザーとは関係なく、`/etc/passwd` に無い名前でよい
  - カレンダーの URL の一部になる（`https://<サーバー名>:5232/<ユーザー名>/`）
- 中身：そのユーザーのログインパスワードだけを書く
  - ファイル全体を ansible-vault で暗号化する
  - 実行時に制御ノードのメモリ上で復号し、その値をパスワードとして登録する。
    ロールが bcrypt でハッシュ化して `/etc/radicale/users` に書き込むので、
    サーバーに平文は残らない
  - 末尾の改行と空白は取り除かれる。パスワードの途中の空白はそのまま使われる
  - bcrypt は先頭の 72 バイトまでしか使わない。日本語などの全角文字は1文字で3バ
    イトになるので、長いパスワードでは 72 バイトを超えないようにする

作り方の例：

```bash
cd ~/ansible
# 作る（開いたエディタにパスワードだけを書いて保存する）
ansible-vault create encrypted_files/radicale/cal.home.arpa/radicale
ansible-vault create encrypted_files/radicale/cal.home.arpa/family
# パスワードを変える
ansible-vault edit encrypted_files/radicale/cal.home.arpa/radicale
# 中身を確かめる
ansible-vault view encrypted_files/radicale/cal.home.arpa/radicale
```

`ansible-vault create` を使うと、平文のファイルを一度も作らずに済む。
すべてのファイルを同じ Vault のパスワードで暗号化しておくと、
実行時に `--ask-vault-pass` で1回入力するだけで済む。

置いたときの構成の例：

```text
~/ansible/encrypted_files/radicale/
├── cal.home.arpa/        # インベントリのホスト名
│   ├── radicale              # 中身は radicale のパスワード（暗号化済み）
│   └── family
└── cal2.home.arpa/       # 2台目のサーバー
    └── radicale
```

- ホスト名のディレクトリの中には、パスワードファイル以外を置かない。
  置いたファイルはすべてユーザーとして扱われる（ドットで始まるファイルは読まない）
- パスワードを変えるには、ファイルの中身を変えて実行する。同じ値なら何も変更しない
- ファイルを消しただけでは、そのユーザーは htpasswd ファイルに残ってログインでき
  る。削除するには、`radicale_users_exclusive: true` にして実行するか、
  `radicale_users_absent` に名前を書く

### vars/main.yaml（上書きを想定しない変数）

ロールの内部で使う変数で、名前の頭にアンダースコアを2つ付けている。

- `__radicale_packages`
  - 値：`radicale`、`python3-bcrypt`、`python3-passlib`、`python3-cryptography`
  - 入れるパッケージ
- `__radicale_user` / `__radicale_group`
  - 値：`radicale`
  - Debian パッケージが作るユーザーとグループ
- `__radicale_service_name`
  - 値：`radicale`
  - systemd のサービス名
- `__radicale_config_path`
  - 値：`/etc/radicale/config`
  - 設定ファイル
- `__radicale_htpasswd_path`
  - 値：`/etc/radicale/users`
  - htpasswd ファイル。設定ファイルの `[auth]` セクションの `htpasswd_filename` に入る
- `__radicale_supported_distribution` / `__radicale_supported_major_versions`
  - 値：`Debian` / `["13"]`
  - 前提確認に使う
- `__radicale_config_base`
  - 値：辞書
  - defaults の変数から組み立てる設定の本体。`[auth]` セクションの `type`
    （`htpasswd`）と `htpasswd_encryption`（`bcrypt`）は、ここで固定している
- `__radicale_config`
  - 値：`__radicale_config_base` と `radicale_config_extra` を再帰的に結合したもの
  - テンプレートに渡す設定
- `__radicale_encrypted_users_path`
  - 値：`radicale_encrypted_users_dir` を絶対パスにし、`/<inventory_hostname>`
    を付けたもの
  - このホストのパスワードファイルを探すディレクトリ

次の2つは変数ファイルではなく、前提確認のタスク（`assert.yaml`）が `set_fact` で作る。

- `__radicale_user_files`：見つけたパスワードファイルのパスのリスト
- `__radicale_loaded_users`：復号したユーザー名とパスワードのリスト。
  パスワードを含むので、これを使うタスクは `no_log: true` にしている

## Dependencies 依存関係

- 他のロールへの依存：なし（`meta/main.yaml` の `dependencies` は空）。
- 必要なコレクション：`~/ansible/requirements.yaml`

```yaml
---
collections:
  - name: community.general
    version: ">=8.3.0"
  - name: community.crypto
    version: ">=2.17.1"
```

PyPI 版の ansible-core だけを入れている場合は、次でコレクションを入れる。
apt 版では同梱されているので不要（理由は「apt 版の Ansible でこのロールが使える
かを確認する方法」を参照）。

```bash
ansible-galaxy collection install -r requirements.yaml
```

## Playbook の例(Example Playbook)

プレイブックでは、実行するタスクファイルを `ansible.builtin.include_role` の
`tasks_from` で1つずつ並べる。タグはプレイブックの各タスクに付け、
実行時に `--tags` で選べるようにしている。ロールの中のタスクにはタグを付けていない。

### ディレクトリ構成

```text
~/ansible/
├── ansible.cfg
├── requirements.yaml
├── radicale.yaml
├── inventory/
│   └── hosts.yaml
├── encrypted_files/
│   └── radicale/
│       └── cal.home.arpa/        # インベントリのホスト名
│           └── radicale              # radicale のパスワード（暗号化済み）
├── role_skeleton/                # README.md.j2 を含むロールのひな形
└── roles/
    └── radicale/
```

### 最小構成

```yaml
# ~/ansible/radicale.yaml
---
- name: Radicale サーバーを構成する
  hosts: radicale
  become: true
  tasks:
    - name: 前提条件を確認する
      ansible.builtin.include_role:
        name: radicale
        tasks_from: assert.yaml
        apply:
          tags: [radicale, radicale_assert, always]
      tags: [radicale, radicale_assert, always]

    - name: パッケージを入れ、保存先の権限を整える
      ansible.builtin.include_role:
        name: radicale
        tasks_from: install.yaml
        apply:
          tags: [radicale, radicale_install]
      tags: [radicale, radicale_install]

    - name: TLS の鍵と証明書を用意する
      ansible.builtin.include_role:
        name: radicale
        tasks_from: tls.yaml
        apply:
          tags: [radicale, radicale_tls]
      tags: [radicale, radicale_tls]

    - name: ログインユーザー（htpasswd）を管理する
      ansible.builtin.include_role:
        name: radicale
        tasks_from: users.yaml
        apply:
          tags: [radicale, radicale_users]
      tags: [radicale, radicale_users]

    - name: 設定ファイルを配置する
      ansible.builtin.include_role:
        name: radicale
        tasks_from: config.yaml
        apply:
          tags: [radicale, radicale_config]
      tags: [radicale, radicale_config]

    - name: サービスを有効化・起動する
      ansible.builtin.include_role:
        name: radicale
        tasks_from: service.yaml
        apply:
          tags: [radicale, radicale_service]
      tags: [radicale, radicale_service]

    - name: 応答を確認する
      ansible.builtin.include_role:
        name: radicale
        tasks_from: verify.yaml
        apply:
          tags: [radicale, radicale_verify]
      tags: [radicale, radicale_verify]
```

```yaml
# ~/ansible/inventory/hosts.yaml
---
all:
  children:
    radicale:
      hosts:
        cal.home.arpa:                # 証明書の CN と SAN になる
          ansible_host: 192.168.20.0  # コンテナの IP アドレス
          ansible_user: root
```

```bash
cd ~/ansible
ansible-vault create encrypted_files/radicale/cal.home.arpa/radicale   # パスワードを書く
ansible-playbook radicale.yaml --ask-vault-pass
```

### 主な変数を上書きする例

手作業で作った証明書をそのまま使い、パスワードファイルの無いユーザーを削除する場
合の例。`tasks:` は最小構成と同じなので省略している。

```yaml
---
- name: Radicale サーバーを構成する
  hosts: radicale
  become: true
  vars:
    radicale_tls_mode: existing          # 既存の鍵と証明書を使う
    radicale_users_exclusive: true       # ファイルが無いユーザーを削除する
    radicale_log_level: warning
    radicale_config_extra:
      storage:
        max_sync_token_age: 2592000
  tasks:
    # 最小構成と同じ include_role を並べる
```

自己署名の証明書を作り直してよい場合は、`radicale_tls_mode: selfsigned` のまま
`radicale_tls_subject_alt_names: ["DNS:cal.home.arpa", "IP:192.168.20.5"]` のよ
うに SAN を足す。

ロールの `tasks/main.yaml` もすべてのタスクファイルを同じ順で読み込むので、
`roles:` に `- role: radicale` と書く形でも全体を適用できる。ただし、
ロールの中にはタグが無いので、この形ではタグによる部分実行はできない。

## その他記載すべき内容

### タグの一覧
タグはロールの中ではなく、プレイブックの各タスク（`include_role`）に付けている。
`include_role` は実行時に読み込む方式なので、次の2か所に同じタグを書く。

- `include_role` 自体の `tags`：`--tags` を指定したときに、その読み込みを行うかを決める
- `apply` の `tags`：読み込んだロールの中のタスクに付く。これが無いと、
  読み込みは行われても中のタスクが飛ばされる

最小構成のプレイブックで付けているタグは次のとおり。

- `radicale`：すべて
- `radicale_assert`：前提確認と、パスワードファイルの読み込み。
  `always` も付けているので、他のタグを指定しても実行される。
  `--skip-tags always` にするとユーザーを読み込めず、`radicale_users` のタスクが失敗する
- `radicale_install`：パッケージ、保存先の所有者
- `radicale_tls`：鍵と証明書
- `radicale_users`：htpasswd のユーザー
- `radicale_config`：設定ファイル
- `radicale_service`：サービスの有効化と起動、保留中の再起動
- `radicale_verify`：応答確認

例：パスワードファイルを足しただけなら、ユーザーのタスクだけを実行できる。

```bash
ansible-playbook radicale.yaml --ask-vault-pass --tags radicale_users
```

### ハンドラ
`Restart radicale`（`radicale_service_manage: true` のときだけ動く）が、
次の変更で実行される。

- 秘密鍵の作成・変更（権限の変更を含む）
- 証明書の作成・作り直し
- 設定ファイルの変更

ユーザーの追加・削除・パスワード変更では再起動しない。Radicale は `[auth]` セク
ションの `htpasswd_cache` が `False`（既定）のとき、ログインのたびに htpasswd フ
ァイルを読み直すため。

### 冪等性・副作用
- 設定ファイルは丸ごと置き換わる：`/etc/radicale/config` はテンプレートで上書き
  する。Debian パッケージ既定の内容や手で書き足した設定は消えるので、
  追加の設定は `radicale_config_extra` で渡す。
- 手作業の証明書は作り直される：`radicale_tls_mode: selfsigned` では、
  既存の証明書が CN・SAN・拡張（CA:FALSE、serverAuth）の条件と違えば作り直す。
  前に手作業で `openssl req -x509` で作った証明書も作り直されるため、
  クライアント（GNOME、DAVx⁵）で信頼登録をやり直す必要がある。
  今の証明書を使い続けるなら `existing` にする。`radicale_server_name`（既定はイ
  ンベントリのホスト名）や SAN を変えた場合も作り直しになる。秘密鍵は、
  種類と曲線（ECC / secp256r1）が同じなら作り直さない。
- 所有者と権限が変わる：鍵（0640）、証明書（0644）、設定ファイル（0640）、
  htpasswd ファイル（0640）、TLS 用ディレクトリ（0750）を `root:radicale` に変え
  る。保存先の中身は再帰的に `radicale:radicale` に変え、
  保存先ディレクトリ自体は 0750 にする。
- ユーザーの削除：`radicale_users_exclusive: true` にすると、
  パスワードファイルが無いユーザーはすべて htpasswd ファイルから消える。
  ファイルを置き忘れたまま実行すると、そのユーザーがログインできなくなるので注意
  する。`radicale_users_absent` に書いたユーザーも消える。どちらの場合もカレンダー
  のデータは消さない。データは保存先の `collection-root/<ユーザー名>/` に残る。
- 通信の切断：設定や証明書が変わると Radicale を再起動するので、
  接続中のクライアントは一瞬切れる。同期は次の機会にやり直されるので、
  データは失われない。
- apt のパッケージ一覧を更新する（`cache_valid_time: 3600`）。

### check mode / diff mode
- check mode：対応。Radicale が入っているホストでは最後まで確認できる。
  応答確認のタスクは check mode では実行しない。
- 証明書署名要求を作るタスクは、ファイルに何も書かないので check mode でも実際に
  動かしている（`check_mode: false`）。community.crypto 2.x は check mode だと要
  求の中身を返さず、次の証明書のタスクが失敗するため。
- Radicale がまだ入っていないホストでは、パッケージの確認の後でメッセージを表示
  し、そのホストの処理を終える。`/etc/radicale` などがまだ無く、
  以降のタスクを確認できないため。
- パスワードファイルの検索と復号は制御ノード上の処理なので、check mode でも実行する。
- diff mode：設定ファイルと、ファイルの所有者・権限の変更は差分が表示される。
  htpasswd のタスクは `no_log: true` なので差分も表示されない。

### テスト方法
Molecule のシナリオ `default` を同梱している。Docker 上の Debian 13 コンテナで
systemd を動かしてロールを適用し、2回目の適用で変更が出ないことと、
PROPFIND の応答（正しいパスワードで 207、誤ったパスワードで 401）を確かめる。

```bash
pip install molecule "molecule-plugins[docker]"
cd ~/ansible/roles/radicale
molecule test
```

- コンテナは privileged で動かし、ホストの `/sys/fs/cgroup` をマウントする。
- シナリオの設定ファイル `molecule.yml` だけは拡張子が `.yml` のまま。
  Molecule がこの名前で決め打ちで探すため。converge と verify のプレイブックは、
  `molecule.yml` の `provisioner.playbooks` で `.yaml` のファイルを指定している。
- このシナリオは、作成環境から Docker Hub に接続できなかったため、
  まだ実行していない。最初に動かしたときに不具合が出たら直す。
- Molecule は PyPI から入れるため、apt 版の Ansible とは別に PyPI 版の
  ansible-core も入る。仮想環境（venv）で分けて使う。
- ansible-lint：`cd ~/ansible && ansible-lint radicale.yaml roles/radicale`

### 既知の制約・注意点
- Debian パッケージの Radicale（3.5.3）だけが対象。共有、空き時間の公開 URL、
  招待メールなど 3.7 以降の機能は使えない。
- 保存先を `/var/lib/radicale` 以外に変えた場合、Debian の systemd ユニットの制
  限で書き込めない可能性がある（未確認）。
- `radicale_listen_hosts` の既定は全インターフェースでの待ち受け。
  ファイアウォールは設定しないので、WAN 側に公開しないことはルーター側で担保する。
- 自己署名証明書のクライアントへの配布と登録は扱わない。証明書は `CA:FALSE` で作
  るが、OpenSSL（curl）と GnuTLS（GNOME オンラインアカウントなどが使う）
  のどちらでも、そのまま信頼済みとして登録できることを確認している。
- Radicale の Web 管理画面から ics ファイルをアップロードするとき、
  保存先名（HREF）はファイル名から英小文字・数字・`-`・`_`・`.` 以外を取り除いて
  作られる。日本語のファイル名は保存先名が空になったり重なったりするので、
  HREF を手で指定する。
- パスワードファイルが暗号化されているかは、ファイルの先頭が `$ANSIBLE_VAULT` で
  始まるかで判定している。判定には制御ノードの `head` コマンドを使う。
- `/.well-known/caldav` による自動検出が使えるかは未確認。
  クライアントには `https://<サーバー名>:5232/<ユーザー名>/` を直接指定する。
- ansible-core 2.16 は上流のサポートがすでに終わっている。
  apt 版を使い続ける場合は、Ubuntu のセキュリティ更新の範囲で使うことになる。

### 変更履歴
- 1.3.0（2026-12-25）：
  - ファイルの拡張子を `.yaml` に統一（Molecule の `molecule.yml` を除く）
  - ロールの中のタグを廃止し、タグはプレイブックの各タスクに付ける形に変更
- 1.2.0（2026-12-25）：
  - ユーザーとパスワードを、
    `<radicale_encrypted_users_dir>/<inventory_hostname>/<ユーザー名>` の暗号化
    したファイルから読む方式に変更
  - `radicale_users` 変数と、プレイブックの `vars_files` を廃止
  - `radicale_encrypted_users_dir`、`radicale_require_encrypted_users`、
    `radicale_users_absent` を追加
- 1.1.1（2026-12-25）：`radicale_users` の説明を追記し、書く場所と `password` が
  必須になる条件を明記
- 1.1.0（2026-12-25）：
  - `radicale_server_name` の既定をインベントリのホスト名に変更
  - vars/main.yml の変数名の頭にアンダースコアを2つ付けた
  - プレイブックを `include_role` の `tasks_from` で読み込む形に変更
  - apt 版の Ansible（ansible-core 2.16.3）に対応し、check mode で証明書のタスク
    が失敗する問題を修正
- 1.0.0（2026-12-23）：初版
