import { describe, it, expect } from "vitest";
import { preprocessWikilinks } from "../src/lib/wikilink";

describe("preprocessWikilinks", () => {
    it("rewrites simple [[slug]] into a markdown link", () => {
        const out = preprocessWikilinks("see [[concepts/wiki]] please", "demoapp");
        expect(out).toBe(
            "see [concepts/wiki](/page/demoapp/concepts%2Fwiki) please"
        );
    });

    it("preserves ? placeholder intent (inside wikilink brackets)", () => {
        const out = preprocessWikilinks("see [[foo?]]", "demoapp");
        expect(out).toBe(
            "see [foo](/page/demoapp/foo?placeholder=true)"
        );
    });

    it("preserves ! broken intent (inside wikilink brackets)", () => {
        const out = preprocessWikilinks("see [[bar!]]", "demoapp");
        expect(out).toBe(
            "see [bar](/page/demoapp/bar?broken=true)"
        );
    });

    it("handles aliased [[slug|alias]] (alias dropped, slug as display)", () => {
        const out = preprocessWikilinks(
            "hello [[person/hermes|Hermes]]",
            "demoapp"
        );
        expect(out).toBe(
            "hello [person/hermes](/page/demoapp/person%2Fhermes)"
        );
    });

    it("handles anchor [[slug#heading]]", () => {
        const out = preprocessWikilinks(
            "see [[foo#section]]",
            "demoapp"
        );
        // #section은 v0.7.5+에서 제거 (URL 충돌 방지, anchor는 다음 단계 후보)
        expect(out).toBe("see [foo](/page/demoapp/foo)");
    });

    it("is a no-op when there are no wikilinks", () => {
        const out = preprocessWikilinks("no links here at all", "demoapp");
        expect(out).toBe("no links here at all");
    });

    it("URL-encodes vault and slug separately", () => {
        const out = preprocessWikilinks(
            "see [[concepts/wiki]] please",
            "raven-lab"
        );
        expect(out).toBe(
            "see [concepts/wiki](/page/raven-lab/concepts%2Fwiki) please"
        );
    });

    it("handles empty content", () => {
        expect(preprocessWikilinks("", "demoapp")).toBe("");
    });

    it("handles multiple wikilinks in one content", () => {
        const out = preprocessWikilinks(
            "[[a]] and [[b]] and [[c]]",
            "demoapp"
        );
        expect(out).toBe(
            "[a](/page/demoapp/a) and [b](/page/demoapp/b) and [c](/page/demoapp/c)"
        );
    });
});