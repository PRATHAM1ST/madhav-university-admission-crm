export function formatParameterType(schema) {
  if (schema.anyOf) return schema.anyOf.map(formatParameterType).join(' or ')
  if (schema.type === 'array' && schema.items?.type) return `array of ${schema.items.type}`
  if (schema.format) return `${schema.type} (${schema.format.replaceAll('-', ' ')})`
  return schema.type || 'Any value'
}

export function exampleText(value) {
  return typeof value === 'string' ? value : JSON.stringify(value)
}

export function describeParameter(parameter) {
  const json = parameter.content?.['application/json']
  const schema = parameter.schema || json?.schema || {}
  return {
    ...parameter,
    schema,
    description: parameter.description || schema.description,
    example: parameter.example ?? json?.example ?? schema.examples?.[0],
    structured: !!json,
  }
}

export function bodyParameters(schema) {
  return Object.entries(schema?.properties || {}).map(([name, property]) => describeParameter({
    name, in: 'JSON body', required: (schema.required || []).includes(name), schema: property,
  }))
}
