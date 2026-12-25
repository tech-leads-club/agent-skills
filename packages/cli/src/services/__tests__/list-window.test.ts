import * as fc from 'fast-check'

import { getListWindowStart } from '../list-window'

describe('getListWindowStart', () => {
  it('keeps the offset when the focused row is already visible', () => {
    expect(getListWindowStart(3, 5, 10, 30)).toBe(3)
  })

  it('moves down to the focused row when the window shrinks', () => {
    expect(getListWindowStart(0, 13, 5, 30)).toBe(9)
  })

  it('moves back when the window grows past the end of the list', () => {
    expect(getListWindowStart(20, 25, 28, 30)).toBe(2)
  })

  it('always shows the focused row and never leaves rows unused', async () => {
    await fc.assert(
      fc.property(
        fc.integer({ min: 1, max: 200 }),
        fc.integer({ min: 1, max: 60 }),
        fc.nat({ max: 200 }),
        fc.nat({ max: 199 }),
        (total, limit, offset, focus) => {
          const focusIndex = focus % total
          const start = getListWindowStart(offset, focusIndex, limit, total)

          expect(start).toBeGreaterThanOrEqual(0)
          expect(start).toBeLessThanOrEqual(focusIndex)
          expect(start + limit).toBeGreaterThan(focusIndex)
          expect(start).toBeLessThanOrEqual(Math.max(0, total - limit))
        },
      ),
    )
  })
})
