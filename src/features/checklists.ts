import { labels, type Rule } from '../../shared/schemas/domain'

export function createRule(category: Rule['category'], field = 'productName', operator: Rule['operator'] = 'present', expected = '', illustrative = true): Rule {
  return { id: crypto.randomUUID(), name: labels[field] ?? field, description: '', category, field, operator, expected, secondary: '',
    severity: 'Major', jurisdiction: '', source: illustrative ? 'InspectFlow illustrative template' : 'Internal checklist',
    version: '1', effectiveDate: '', evidence: '', illustrative }
}

