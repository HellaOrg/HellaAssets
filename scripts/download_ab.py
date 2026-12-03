#!/usr/bin/env python3

import argparse
from concurrent.futures import ThreadPoolExecutor
import json
import os
import re
import requests
import time
import zipfile


HASH_SUFFIX = re.compile(r'\.[0-9a-f]{6}(?=\.ab$)')


def strip_hash(name):
    return HASH_SUFFIX.sub('', name)


def download_file(item, assets_url, download_dir, session):
    filename = item['name']
    print(round(item['totalSize'] / 1e6, 1), 'MB', filename)

    safe_name = filename.replace('/', '_').replace('#', '__').rsplit('.', 1)[0] + '.dat'
    path = os.path.join(download_dir, safe_name)

    for attempt in range(5):
        try:
            url = f"{assets_url}/{safe_name}"
            with session.get(url, stream=True, timeout=30) as r:
                r.raise_for_status()
                with open(path, "wb") as f:
                    for chunk in r.iter_content(chunk_size=1024 * 1024):
                        if chunk:
                            f.write(chunk)

            with zipfile.ZipFile(path) as z:
                for info in z.infolist():
                    info.filename = strip_hash(info.filename)
                    z.extract(info, download_dir)

            os.remove(path)
            return

        except Exception as e:
            print(f"Attempt {attempt+1} failed for {filename}: {e}")
            time.sleep(2 ** attempt)

    print(f"Failed to download {filename}")


def main():
    parser = argparse.ArgumentParser(description='CLI tool to download Arknights "hot update" asset files.')
    parser.add_argument('--server', type=str, dest='server', choices=['cn', 'en'], required=True, help='Server to download from.')
    parser.add_argument('--dest', type=str, dest='dest', default='download', help='Directory to download files into.')
    parser.add_argument('--old-list', type=str, dest='old_list', default='hot_update_list.json', help='Path to old hot update list.')
    parser.add_argument('--always', type=str, dest='always', default='', help='Semi-colon separated list of filenames to always download. Uses substring matching. Takes precedence over --skip-download.')
    parser.add_argument('--skip', type=str, dest='skip', default='', help='Semi-colon separated list of filenames to skip. Uses substring matching.')
    args = parser.parse_args()

    server_urls = {
        'cn': 'https://ak-conf.hypergryph.com/config/prod/b/network_config',
        'en': 'https://ak-conf.arknights.global/config/prod/official/network_config'
    }
    server_url = server_urls[args.server]
    dest = args.dest
    old_list_file = args.old_list
    always_downloads = args.always.split(';') if len(args.always) > 0 else []
    skip_downloads = args.skip.split(';') if len(args.skip) > 0 else []

    network_config = requests.get(server_url).json()
    network_contents = json.loads(network_config['content'])
    network_urls = network_contents['configs'][network_contents['funcVer']]['network']
    res_version = requests.get(network_urls['hv'].replace('{0}', 'Android')).json()['resVersion']
    assets_url = f'{network_urls["hu"]}/Android/assets/{res_version}'

    if not os.path.exists(old_list_file) or os.stat(old_list_file).st_size == 0:
        old_list = {'versionId': '', 'abInfos': []}
    else:
        with open(old_list_file, 'r') as f:
            old_list = json.load(f)
            if (old_list['versionId'] == res_version and not always_downloads):
                print('Up to date.')
                exit(0)

    new_list = requests.get(f'{assets_url}/hot_update_list.json').json()
    with open(old_list_file, 'w') as f:
        f.write(json.dumps(new_list))
        print(f'Updated {old_list_file}: {old_list["versionId"]} -> {res_version}')

    os.makedirs(dest, exist_ok=True)
    session = requests.Session()
    old_hashes = {strip_hash(x['name']): x['hash'] for x in old_list['abInfos']}
    with ThreadPoolExecutor(max_workers=4) as executor:
        for item in new_list['abInfos']:
            filename = strip_hash(item['name'])
            hash = item['hash']

            is_force_file = any(always in filename or always == filename for always in always_downloads)
            is_skip_file = any(x for x in skip_downloads if x in filename)
            is_old_file = old_hashes.get(filename) == hash

            if is_force_file:
                pass
            else:
                if is_skip_file:
                    # print('Skipping', round(item['totalSize']/1000/1000, 1), 'MB', filename)
                    continue
                if is_old_file:
                    continue

            executor.submit(download_file, item, assets_url, dest, session)


if __name__ == "__main__":
    main()
