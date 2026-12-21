import { promises as fs } from "node:fs";
import path from "node:path";
import { NextResponse } from "next/server";

export async function GET() {
  if (process.env.NEXT_PUBLIC_USE_FIXTURES !== "true") {
    return NextResponse.json(
      {
        error: {
          status: 404,
          code: "not_found",
          message: "Not found",
          details: null,
        },
      },
      { status: 404 },
    );
  }

  const mdPath = path.join(
    process.cwd(),
    "..",
    "docs",
    "api",
    "examples",
    "report_markdown.md",
  );
  const content = await fs.readFile(mdPath, "utf-8");

  return new NextResponse(content, {
    status: 200,
    headers: {
      "Content-Type": "text/markdown; charset=utf-8",
      "Content-Disposition": 'attachment; filename="casemind_report.md"',
      "Cache-Control": "no-store",
    },
  });
}
