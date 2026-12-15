# Ideabro AI brand kit (source of truth)

Every Instagram and Facebook post is built from the templates in this folder.
When a rule here changes, update this file and templates/post.html together.

## Look
- Black and white branding only. Photos and clips stay real and in their own colours.
- Visuals: real photos, official screenshots and official demo clips from the web, or realistic AI images. No abstract placeholder graphics.
- One font: Inter. Headlines use Inter Display Black, uppercase. Body uses Inter Regular, with Bold for key words.
- Accent: key words of a headline sit in a solid white box with black text ([word] in the template).
- No source, date or "verified" tags on the image. Credit the source in the caption.

## Logo
- Small black rounded-square tile with a thin light border and the white IB mark.
- On covers: tile (44px) + "ideabro.ai" with ".ai" in grey, top left.
- In post headers: tile (62px) + "Ideabro AI" + verified mark, with "@ideabro.ai" small and grey below.

## Formats (1080 x 1350 unless noted)
| Layout  | Use |
|---------|-----|
| cover   | First slide of every carousel and single news posts. Full photo, headline at the bottom, "Swipe" arrow. |
| video   | Video carousel slide: header + one sentence on top, 16:9 clip below. Build the PNG, then run compose.py. |
| card    | Same as video but with a still image (screenshot or photo). |
| end     | The fixed ending card: templates/end-card.png (designed by Sir, 1080 x 1350). Use it unchanged as the last slide of every carousel. The coded "end" layout is only a fallback. |
| reel    | 1080 x 1920 reel frame: header + hook on top, clip below. |

## Carousel recipe
1. cover  2-5. video or card slides (one fact each)  6. end

## How to build
    python3 templates/render.py jobs.json out/
    python3 templates/compose.py out/02.png clip.mp4 out/02.mp4 0 10
See examples/video-carousel/ for a full worked example (jobs.json, sources.txt, finished slides).
