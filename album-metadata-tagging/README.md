# Album Metadata Tagging

为本地专辑批量补齐歌曲标签和内嵌封面。根据同一发行版本整理曲序和署名，先预览变更，再写入已读回核验的副本。支持 MP3、FLAC 和 M4A（AAC 或 ALAC）。

Batch-tag local albums with release-specific credits, track numbers, and embedded cover art. Review a per-file preview, then write verified copies to a new directory.

## 在 Codex 中使用

把整个 `album-metadata-tagging` 目录放到 Codex 能发现技能的位置。示例请求如下。

> 用 $album-metadata-tagging 整理这个专辑目录。曲序按附带的曲目表，保留现场版和加曲的版本名，补齐内嵌封面，输出已核验的副本。

## 直接运行脚本

需要 Python 3.10 或更新版本。在技能目录执行以下命令，也可以在已有虚拟环境中运行。

~~~text
python -m pip install -r scripts/requirements.txt
python scripts/tag_album.py "path/to/album" "path/to/plan.json"
python scripts/tag_album.py "path/to/album" "path/to/plan.json" --output "path/to/tagged-album"
~~~

参考 [虚构专辑清单](assets/example-plan.json)，填写实际文件名和标签。`file` 和 `cover` 用专辑目录内的相对路径，子目录用 `/` 分隔。清单列出的曲目会按原文件名和相对结构复制到新的输出目录。只需写入文本标签时可省略 `cover`。脚本只修改标签，不转码。

| 清单字段 | 值 |
| --- | --- |
| `title`、`artist`、`album`、`album_artist`、`genre`、`composer`、`comment` | 非空文本。逐曲设置 `title`。 |
| `date` | `"2024"` 或 `"2024-09-06"`。 |
| `track`、`disc` | `"2/10"` 同时写编号和总数。`"2"` 沿用有效的现有总数。逐曲设置 `track`。 |
| `producer`、`label`、`catalog_number`、`barcode`、`isrc` | 非空文本。M4A 以自定义字段写入，显示取决于播放器。 |

提供 JPEG 或 PNG 时，MP3 和 FLAC 会替换标记为正面的图片并保留其余图片。M4A 的封面列表无正反面标记，脚本替换第一张并保留之后的图片。预览会显示计划字段的当前值和目标值，以及现有图片数量。

写入通过 [Mutagen ID3](https://mutagen.readthedocs.io/en/latest/api/id3.html)、[FLAC](https://mutagen.readthedocs.io/en/latest/api/flac.html) 和 [MP4](https://mutagen.readthedocs.io/en/latest/api/mp4.html) 接口完成。核验覆盖计划内的字段和指定封面的字节。
