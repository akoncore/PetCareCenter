"""Generate a Postman v2.1 collection from the validated OpenAPI YAML."""
import json
import re
from pathlib import Path
import yaml

ROOT = Path(__file__).resolve().parents[1]
schema = yaml.safe_load((ROOT / 'docs/openapi.yaml').read_text(encoding='utf-8'))


def example(spec, depth=0):
    if depth > 6:
        return None
    if '$ref' in spec:
        return example(schema['components']['schemas'][spec['$ref'].split('/')[-1]], depth + 1)
    if 'allOf' in spec:
        return example(spec['allOf'][0], depth + 1)
    if spec.get('enum'):
        return spec['enum'][0]
    if spec.get('type') == 'object' or 'properties' in spec:
        return {key: example(value, depth + 1) for key, value in spec.get('properties', {}).items()
                if not value.get('readOnly') and key in spec.get('required', [])}
    if spec.get('type') == 'array':
        return [example(spec.get('items', {}), depth + 1)]
    if spec.get('type') == 'boolean':
        return True
    if spec.get('type') in ('integer', 'number'):
        return spec.get('minimum', 1)
    if spec.get('minLength'):
        return 'ExamplePassword444!' if spec['minLength'] >= 8 else 'example'
    return {'date-time': '{{starts_at}}', 'date': '{{date}}', 'uuid': '{{pet_id}}',
            'email': '{{email}}'}.get(spec.get('format'), 'example')


items = []
for path, operations in schema['paths'].items():
    for method, operation in operations.items():
        if method not in {'get', 'post', 'patch', 'put', 'delete'}:
            continue
        url = '{{base_url}}' + re.sub(r'\{([^}]+)\}', r'{{\1}}', path)
        request = {'method': method.upper(), 'url': url, 'header': []}
        security = operation.get('security', schema.get('security', []))
        if not security or {} in security:
            request['auth'] = {'type': 'noauth'}
        body = operation.get('requestBody', {}).get('content', {}).get('application/json')
        if body:
            request['header'].append({'key': 'Content-Type', 'value': 'application/json'})
            request['body'] = {'mode': 'raw', 'raw': json.dumps(example(body['schema']), indent=2),
                               'options': {'raw': {'language': 'json'}}}
        for parameter in operation.get('parameters', []):
            if parameter.get('in') == 'header':
                request['header'].append({'key': parameter['name'], 'value': '{{' + parameter['name'].lower().replace('-', '_') + '}}'})
        params = [p for p in operation.get('parameters', []) if p.get('in') == 'query']
        if params:
            request['url'] = {'raw': url, 'host': ['{{base_url}}'],
                              'path': re.sub(r'\{([^}]+)\}', r'{{\1}}', path).strip('/').split('/'),
                              'query': [{'key': p['name'], 'value': '{{' + p['name'] + '}}',
                                         'disabled': not p.get('required', False)} for p in params]}
        items.append({'name': operation.get('operationId', method + ' ' + path), 'request': request})
collection = {
    'info': {'name': 'PetCareCenter API', 'schema': 'https://schema.getpostman.com/json/collection/v2.1.0/collection.json'},
    'auth': {'type': 'apikey', 'apikey': [{'key': 'key', 'value': 'Authorization', 'type': 'string'},
             {'key': 'value', 'value': 'Token {{token}}', 'type': 'string'}, {'key': 'in', 'value': 'header', 'type': 'string'}]},
    'variable': [{'key': 'base_url', 'value': 'http://localhost:8000'}, {'key': 'token', 'value': ''}, {'key': 'idempotency_key', 'value': ''}],
    'item': items,
}
(ROOT / 'docs/PetCareCenter.postman_collection.json').write_text(json.dumps(collection, indent=2) + '\n', encoding='utf-8')
