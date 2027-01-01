import sys, asyncio
from pathlib import Path
import pymupdf as pdf
sys.path.insert(0,str(Path(__file__).parent/"ocr_lib"))
from winrt.windows.media.ocr import OcrEngine
from winrt.windows.storage.streams import InMemoryRandomAccessStream, DataWriter
from winrt.windows.graphics.imaging import BitmapDecoder

async def read(data):
    engine=OcrEngine.try_create_from_user_profile_languages()
    if not engine: raise RuntimeError("Lokale Windows-OCR fehlt")
    stream=InMemoryRandomAccessStream()
    writer=DataWriter(stream)
    writer.write_bytes(data)
    await writer.store_async()
    stream.seek(0)
    decoder=await BitmapDecoder.create_async(stream)
    bitmap=await decoder.get_software_bitmap_async()
    result=await engine.recognize_async(bitmap)
    lines=[]
    for line in result.lines:
        row=[]
        for word in line.words:
            r=word.bounding_rect
            row.append((word.text,(r.x,r.y,r.x+r.width,r.y+r.height)))
        lines.append(row)
    bitmap.close()
    writer.close()
    stream.close()
    return lines

def scan(page,cache,full=False):
    # Work in unrotated PDF coordinates even on rotated pages.
    rotation=page.rotation
    try:
        page.set_rotation(0)
        regions=[page.rect] if full else [pdf.Rect(i["bbox"]) & page.rect for i in page.get_image_info()]
        for rect in regions:
            if rect.is_empty: continue
            limit=min(3800,OcrEngine.max_image_dimension)/max(rect.width,rect.height)
            passes=[3.5,2.25,4.35] if rect.get_area()>page.rect.get_area()*.65 else [3.5]
            for scale in dict.fromkeys(min(x,limit) for x in passes):
                pix=page.get_pixmap(matrix=pdf.Matrix(scale,scale),clip=rect)
                if min(pix.width,pix.height)<40: continue
                key=(pix.width,pix.height,pix.digest)
                if key not in cache:
                    if len(cache)>=32: cache.clear()
                    cache[key]=asyncio.run(read(pix.tobytes()))
                for row in cache[key]:
                    yield [(word,((a+pix.x)/scale-1,(b+pix.y)/scale-1,(c+pix.x)/scale+1,(d+pix.y)/scale+1)) for word,(a,b,c,d) in row]
    finally:
        page.set_rotation(rotation)
