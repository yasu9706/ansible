#!/usr/bin/env python3
"""dnf (dnf4) 環境でセキュリティ更新が必要なパッケージを1行に1つずつ出力する。

updateinfo のセキュリティアドバイザリに含まれる、インストール済みパッケージの
更新版を対象とする。名前とアーキテクチャの組ごとに、最新のセキュリティ更新版を選ぶ。

出力形式: dnf にそのまま渡せる NEVRA「名前-[エポック:]バージョン-リリース.アーキテクチャ」
  エポックは 0 でないときだけ付く。複数のアーキテクチャが入っていれば1行ずつ出力する。
"""

import dnf


def main():
    with dnf.Base() as base:
        base.conf.read()
        base.read_all_repos()
        base.fill_sack(load_system_repo=True, load_available_repos=True)

        query = (
            base.sack.query()
            .upgrades()
            .filter(advisory_type='security')
            .latest()
        )
        specs = [
            f'{pkg.name}-{pkg.evr}.{pkg.arch}'
            for pkg in sorted(query, key=lambda pkg: (pkg.name, pkg.arch))
        ]

    for spec in specs:
        print(spec)


if __name__ == '__main__':
    main()
