from rest_framework.renderers import JSONRenderer


class ERPJSONRenderer(JSONRenderer):
    """Use the ERP data/response envelope while keeping real HTTP status codes."""
    def render(self, data, accepted_media_type=None, renderer_context=None):
        context = renderer_context or {}
        response = context.get('response')
        successful = response is None or response.status_code < 400
        payload = {'data': data if successful else {},
            'response': {'n': 1 if successful else 0,
                'msg': 'Request completed successfully' if successful else 'Request failed',
                'status': 'success' if successful else 'error'}}
        if not successful:
            payload['errors'] = data
        return super().render(payload, accepted_media_type, renderer_context)
