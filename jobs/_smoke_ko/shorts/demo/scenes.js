// Korean portrait fixture of the smoke test: Korean captions, labels and narration in a 1080x1920 frame.
import { keyFigure, payoffCard, shortEndCard, block } from '/engine/templates_vertical.js';
import { C, W, H, rrect } from '/engine/core.js';

export const hook = () => keyFigure({ kind: 'custom', tag: 'paper2video', color: C.cyan,
  draw(ctx, S, { zone }) {
    const u = (S.t * .35) % 1;
    for (let i = 0; i < 7; i++) rrect(ctx, 60 + i * 140, H - 200 - ((u + i / 7) % 1) * (H - 200), 100, 180, 24, C.cyan, null, 0, .22);
    rrect(ctx, 150, 560, W - 300, H - 620, 70, null, C.white, 10, .9);
    block(ctx, '예시 그림 (illustration)', zone.x + 8, zone.y + zone.h - 54, zone.w, { size: 36, color: '#cfd8e3' });
  } });
export const payoff = () => payoffCard({ value: '60.9', unit: '점', label: '예시 지표, 새 방법', qualifier: '스모크 테스트용 숫자예요. 논문 값이 아니에요. 높을수록 좋아요.', tag: 'paper2video',
  rows: [{ label: '기준 모델', value: 59.2 }, { label: '새 방법', value: 60.9 }], limit: { text: '숫자에 붙는 조건이나 한계는 여기에 나와요.', at: 1 } });
export const steps = () => keyFigure({ heading: '주행 기록에서 라벨까지', kind: 'steps', tag: 'paper2video',
  steps: [{ text: '주행 기록', sub: '카메라 영상', color: C.cyan }, { text: '모델' }, { text: '라벨과 3D 장면', sub: '시뮬레이션에 바로 사용', color: C.orange }] });
export const end = () => shortEndCard({ title: 'paper2video 한국어 세로 테스트', cta: '전체 영상: 아래 링크를 누르세요', ctaReels: '전체 영상은 유튜브에서', lines: ['논문 없음 · 세로 1080 x 1920'] });
