import { describe, expect, it } from "vitest";
import { parseSSE } from "./api";
import { citationClaims, linkCitations, slug, tokenize } from "./lib";
import type { Claim } from "./types";

describe("parseSSE", () => {
  it("splits complete events and keeps the partial tail", () => {
    const { events, rest } = parseSSE(
      'event: step\ndata: {"node":"planner"}\n\nevent: result\ndata: {"a":1}\n\nevent: err',
    );
    expect(events).toEqual([["step", '{"node":"planner"}'], ["result", '{"a":1}']]);
    expect(rest).toBe("event: err");
  });

  it("handles CRLF line endings", () => {
    const { events } = parseSSE("event: start\r\ndata: {}\r\n\r\n");
    expect(events).toEqual([["start", "{}"]]);
  });
});

describe("citations", () => {
  const claims: Claim[] = [
    { text: "A is true.", cites: [1], status: "supported" },
    { text: "B and C.", cites: [2, 3], status: "flagged" },
  ];
  const text = "A is true [1]. B and C [2][3].";

  it("maps each citation occurrence to its claim", () => {
    const m = citationClaims(text, claims);
    expect(m.map((c) => c?.status)).toEqual(["supported", "flagged", "flagged"]);
  });

  it("returns no mapping when the counts disagree", () => {
    expect(citationClaims("No cites here.", claims)).toEqual([]);
  });

  it("tokenizes text with running citation indexes", () => {
    const { tokens, next } = tokenize("x [4] y [5]", 2);
    expect(tokens).toEqual([
      { t: "text", v: "x " }, { t: "cite", n: 4, i: 2 }, { t: "text", v: " y " }, { t: "cite", n: 5, i: 3 },
    ]);
    expect(next).toBe(4);
  });

  it("turns citations into numbered anchors for markdown", () => {
    expect(linkCitations("a [1] b [1]")).toBe("a [1](#cite-1-0) b [1](#cite-1-1)");
  });
});

it("slugifies topics for filenames", () => {
  expect(slug("How CRISPR works?!")).toBe("how-crispr-works");
  expect(slug("???")).toBe("content");
});

describe("publishing helpers", () => {
  const long = "https://example.com/" + "a".repeat(200);
  it("counts links as 23 characters like X does", async () => {
    const { xLength } = await import("./lib");
    expect(xLength(`see ${long}`)).toBe(4 + 23);
  });
  it("packs source links into posts within 280 characters", async () => {
    const { xLength, xSourcePosts } = await import("./lib");
    const sources = Array.from({ length: 12 }, (_, i) => ({ n: i + 1, url: long, title: "" }));
    const posts = xSourcePosts(sources);
    expect(posts.length).toBeGreaterThan(1);
    expect(posts[0].startsWith(`Sources 1/${posts.length}`)).toBe(true);
    for (const p of posts) expect(xLength(p)).toBeLessThanOrEqual(280);
    expect(posts.join("\n").match(/\[\d+\]/g)).toHaveLength(12);
  });
  it("builds pre-filled composer links", async () => {
    const { linkedinIntent, xIntent } = await import("./lib");
    expect(xIntent("a b&c")).toBe("https://x.com/intent/post?text=a%20b%26c");
    expect(linkedinIntent("hi")).toContain("shareActive=true&text=hi");
  });
});
