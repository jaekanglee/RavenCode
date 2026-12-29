/* 그래프 노드 호버 판정 영역 = 화면에 그려진 원.
 *
 *  nodePointerAreaPaint(호버 판정)가 중요도(PageRank) 배율을 빼고 계산해서
 *  큰 노드일수록 보이는 원보다 판정 영역이 훨씬 작았다. 두 곳이 paintedNodeRadius 하나를 쓴다.
 */
import { describe, expect, it } from "vitest";
import { nodeSize, paintedNodeRadius } from "../src/components/GraphCanvas";

describe("paintedNodeRadius", () => {
  it("중요도 배율을 반영한다 — 그려지는 크기와 같다", () => {
    const hub = { weight: 9, importance: 0.3 };
    const total = 10;
    expect(paintedNodeRadius(hub, false, total, 1)).toBe(nodeSize(9, "normal", 0.3, total));
    expect(paintedNodeRadius(hub, false, total, 1)).toBeGreaterThan(nodeSize(9, "normal"));
  });

  it("호버로 커진 만큼(__grow)과 포커스 깊이 배율도 반영한다", () => {
    const base = paintedNodeRadius({ weight: 4 }, true, 5, 1);
    expect(paintedNodeRadius({ weight: 4, __grow: 1 }, true, 5, 1)).toBeGreaterThan(base);
    expect(paintedNodeRadius({ weight: 4 }, true, 5, 0.88)).toBeCloseTo(base * 0.88);
  });
});
