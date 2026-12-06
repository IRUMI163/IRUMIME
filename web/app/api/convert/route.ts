import { NextRequest, NextResponse } from "next/server";

export async function GET(req: NextRequest) {
  const text = req.nextUrl.searchParams.get("text")?.trim() ?? "";
  if (!text || text.length > 120) {
    return NextResponse.json({ candidates: [text] });
  }

  try {
    const url = `https://www.google.com/transliterate?langpair=ja-Hira|ja&text=${encodeURIComponent(text)}`;
    const res = await fetch(url, { next: { revalidate: 3600 } });
    if (!res.ok) {
      return NextResponse.json({ candidates: [text] });
    }
    const data = (await res.json()) as Array<[string, string[]]>;
    if (!Array.isArray(data) || data.length === 0) {
      return NextResponse.json({ candidates: [text] });
    }

    const top1 = data.map((seg) => seg[1]?.[0] ?? seg[0]).join("");
    // Generate alternative candidates by varying the last or most ambiguous segment
    const altSet = new Set<string>([top1]);
    for (let sIdx = 0; sIdx < data.length; sIdx++) {
      const alts = data[sIdx][1] ?? [];
      for (let aIdx = 1; aIdx < Math.min(alts.length, 4); aIdx++) {
        const built = data
          .map((seg, i) => (i === sIdx ? alts[aIdx] : seg[1]?.[0] ?? seg[0]))
          .join("");
        altSet.add(built);
      }
    }

    return NextResponse.json({ candidates: Array.from(altSet).slice(0, 6) });
  } catch {
    return NextResponse.json({ candidates: [text] });
  }
}
