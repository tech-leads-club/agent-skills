import sitemap from '../../../app/sitemap'
import { catalog } from '../../catalog'
import { SITE_URL } from '../site'
import { absoluteUrl, routes } from '../urls'

describe('sitemap', () => {
  const urls = sitemap().map((entry) => entry.url)

  it('lists only trailing-slashed URLs on the site origin, so none of them answers with a redirect', () => {
    for (const url of urls) {
      expect(url.startsWith(`${SITE_URL}/`)).toBe(true)
      expect(url.endsWith('/')).toBe(true)
    }
  })

  it('lists every skill page and no URL twice', () => {
    for (const skill of catalog.skills) {
      expect(urls).toContain(absoluteUrl(routes.skill(skill.id)))
    }
    expect(new Set(urls).size).toBe(urls.length)
  })

  it('leaves out the noindex per-agent pages but keeps the agents hub', () => {
    expect(urls).toContain(absoluteUrl(routes.agents()))
    for (const agent of catalog.agents) {
      expect(urls).not.toContain(absoluteUrl(routes.agent(agent.id)))
    }
  })
})
