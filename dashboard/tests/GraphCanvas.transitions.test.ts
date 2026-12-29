/* 그래프 전환 애니메이션 — 호버 흐림/링크 페이드/라벨 줌 페이드가 뚝 끊기지 않고 이어진다.
 *
 *  approachValue  : 프레임 간격(dt)만큼 목표값으로 지수 접근, 충분히 가까우면 목표값에 붙는다
 *  labelZoomAlpha : 라벨이 켜지는 줌(shouldShowLabel)부터 서서히 진해진다 — 켜지는 시점은 그대로
 *  mixColor       : 두 색(hex/rgb/rgba) 사이를 RGBA로 보간
 */
import { describe, expect, it } from "vitest";
import { approachValue, labelZoomAlpha, shouldShowLabel } from "../src/components/GraphCanvas";
import { mixColor } from "../src/lib/graph/render";

describe("approachValue", () => {
  it("한 프레임에 목표로 일부만 다가가고, 여러 프레임 뒤 도달한다", () => {
    const first = approachValue(0, 1, 16);
    expect(first).toBeGreaterThan(0);
    expect(first).toBeLessThan(0.5);

    let v = 0;
    for (let i = 0; i < 20; i++) v = approachValue(v, 1, 16); // 약 320ms
    expect(v).toBe(1);
  });

  it("감소 방향도 같고, dt=0이면 그대로다", () => {
    expect(approachValue(1, 0, 16)).toBeLessThan(1);
    expect(approachValue(0.4, 1, 0)).toBe(0.4);
  });
});

describe("labelZoomAlpha", () => {
  const leaf = { type: "concept", weight: 1 };
  const mid = { type: "concept", weight: 4 };

  it("라벨이 꺼진 줌에서는 0이다 (shouldShowLabel과 같은 판정)", () => {
    expect(shouldShowLabel(mid, 0.9, false, false, false)).toBe(false);
    expect(labelZoomAlpha(mid, 0.9, false)).toBe(0);
    expect(labelZoomAlpha(leaf, 2.0, false)).toBe(0);
  });

  it("켜지는 줌 직후에는 옅고, 더 확대하면 완전히 진해진다", () => {
    const justOn = labelZoomAlpha(mid, 1.05, false);
    expect(shouldShowLabel(mid, 1.05, false, false, false)).toBe(true);
    expect(justOn).toBeGreaterThan(0);
    expect(justOn).toBeLessThan(1);
    expect(labelZoomAlpha(mid, 1.6, false)).toBe(1);
  });

  it("단말 노드도 전체 라벨 줌을 넘으면 서서히 나타난다", () => {
    expect(labelZoomAlpha(leaf, 2.6, false)).toBeGreaterThan(0);
    expect(labelZoomAlpha(leaf, 2.6, false)).toBeLessThan(1);
    expect(labelZoomAlpha(leaf, 4, false)).toBe(1);
  });
});

describe("mixColor", () => {
  it("양 끝은 원래 색, 중간은 RGBA 보간", () => {
    expect(mixColor("rgba(0, 0, 0, 0)", "rgba(200, 100, 50, 1)", 0)).toBe("rgba(0, 0, 0, 0)");
    expect(mixColor("rgba(0, 0, 0, 0)", "rgba(200, 100, 50, 1)", 1)).toBe("rgba(200, 100, 50, 1)");
    expect(mixColor("rgba(0, 0, 0, 0)", "rgba(200, 100, 50, 1)", 0.5)).toBe("rgba(100, 50, 25, 0.5)");
  });

  it("hex와 rgb도 받는다", () => {
    expect(mixColor("#000000", "rgb(100, 100, 100)", 0.5)).toBe("rgba(50, 50, 50, 1)");
  });
});
