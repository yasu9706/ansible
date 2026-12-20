#!/usr/bin/env python3
"""apt 環境でセキュリティ更新が必要なパッケージを1行に1つずつ出力する。

候補バージョンの配布元が *-security アーカイブ（またはセキュリティ用サイト）の
インストール済みパッケージを対象とする。

出力形式: apt にそのまま渡せる「パッケージ名=バージョン」
  外部アーキテクチャのパッケージは「パッケージ名:アーキテクチャ=バージョン」
"""

import apt


def is_security(version):
    """候補バージョンがセキュリティアーカイブ由来か判定する。"""
    return any(
        origin.archive.endswith('-security') or 'security' in origin.site
        for origin in version.origins
    )


def main():
    cache = apt.Cache()
    # 新しい依存関係が必要で通常の upgrade では保留される更新（カーネルなど）も含める
    cache.upgrade(dist_upgrade=True)

    targets = sorted(
        (
            pkg for pkg in cache.get_changes()
            if pkg.is_upgradable and is_security(pkg.candidate)
        ),
        key=lambda pkg: pkg.name,
    )
    for pkg in targets:
        print(f'{pkg.name}={pkg.candidate.version}')


if __name__ == '__main__':
    main()
