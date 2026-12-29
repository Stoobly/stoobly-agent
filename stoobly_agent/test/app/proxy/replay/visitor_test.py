import json
import pdb

import pytest

from stoobly_agent.lib.utils import jmespath

class TestReplace():
    def test_replace_nested_dashed_key(self) -> None:
        data = {'headers': {'x-request-id': 'abc'}}
        jmespath.search('headers.x-request-id', data, {'replacements': ['*']})
        assert data == {'headers': {'x-request-id': '*'}}

    @pytest.mark.parametrize('name', [
        'user.api-key',
        'card-numbers[]',
        'user-data[0]',
        'user-data[token]',
        'user-data[access-token]',
        'cards[]',
        'user[token]',
    ])
    def test_replace_literal_key_that_looks_like_a_path(self, name: str) -> None:
        data = {name: 'secret', 'id': 1}
        jmespath.search(name, data, {'replacements': ['*']})
        assert data == {name: '*', 'id': 1}

    def test_replace_both_path_and_literal_key(self) -> None:
        data = {'user': {'api-key': 'a'}, 'user.api-key': 'b'}
        jmespath.search('user.api-key', data, {'replacements': ['*']})
        assert data == {'user': {'api-key': '*'}, 'user.api-key': '*'}

    def test_replace_path_does_not_add_literal_key(self) -> None:
        data = {'id': 1}
        jmespath.search('user.api-key', data, {'replacements': ['*']})
        assert data == {'id': 1}

    def test_a(self):
        a = {'foo': 1}
        jmespath.search('foo', a, { 'replacements': ['*'] })
        assert self.equals(a, {'foo': '*'}), print(a)

    def test_b(self):
        a = {'foo': { 'bar': 1 }}
        jmespath.search('foo.bar', a, { 'replacements': ['*'] })
        assert self.equals(a, {'foo': { 'bar': '*' }}), print(a)

    def test_c(self):
        a = [1]
        jmespath.search('[*]', a, { 'replacements': ['*'] })
        assert self.equals(a, ['*']), print(a)

    def test_d(self):
        a = [[1]]
        jmespath.search('[0][0]', a, { 'replacements': ['*'] })
        assert self.equals(a, ([['*']])), print(a)

    def test_e(self):
        a = [{'a': 1}]
        jmespath.search('[*].a', a, { 'replacements': ['*'] })
        assert self.equals(a, [{'a': '*'}]), print(a)

    def test_f(self):
        a = [{'a': [{'a': 1}]}]
        jmespath.search('[*].a[*].a', a, { 'replacements': ['*'] })
        assert self.equals(a, [{'a': [{'a': '*'}]}]), print(a)

    def test_g(self):
        a = [{'a': [{'a': {'a': [{'a': 1}]}}]}]
        jmespath.search('[*].a[*].a.a[*].a', a, { 'replacements': ['*'] })
        assert self.equals(a, [{'a': [{'a': {'a': [{'a': '*'}]}}]}]), print(a)

    def test_h(self):
        a = [{'a': [{'a': {'a': [{'a': 1}, {'a': 2}]}}]}]
        jmespath.search('[*].a[*].a.a[*].a', a, { 'replacements': ['*'] })
        assert self.equals(a, [{'a': [{'a': {'a': [{'a': '*'}, {'a': '*'}]}}]}]), print(a)

    def test_i(self):
        a = [{'a': 1}, {'a': 2}, {'a': 3}]
        jmespath.search('[*].a', a, { 'replacements': ['*'] })
        assert self.equals(a, [{'a': '*'}, {'a': '*'}, {'a': '*'}]), print(a)

    def test_j(self):
        a = [{'a': 1}, {'a': 'a'}, {'a': None}]
        jmespath.search('[*].a', a, { 'replacements': ['*'] })
        assert self.equals(a, [{'a': '*'}, {'a': '*'}, {'a': '*'}]), print(a)

    def test_k(self):
        a = {'a': [{'a': {'a': 1}}, {'a': {'a': 2}}]}
        jmespath.search('a[*].a.a', a, { 'replacements': ['*'] })
        assert self.equals(a, {'a': [{'a': {'a': '*'}}, {'a': {'a': '*'}}]}), print(a)

    def test_l(self):
        a = {'a': [{'a': {'a': 1}}, {'a': {'a': 2}}, {'a': {'a': 3}}, {'a': {'a': 4}}]}
        jmespath.search('a[*].a.a', a, { 'replacements': ['*', '**', '***', '****'] })
        assert self.equals(a, {'a': [{'a': {'a': '*'}}, {'a': {'a': '**'}}, {'a': {'a': '***'}}, {'a': {'a': '****'}}], }), print(a)

    def test_m(self):
        a = {'a': [[{'a': 1}], [{'a': 2}]]}
        jmespath.search('a[*][*].a', a, { 'replacements': ['*'] })
        assert self.equals(a, {'a': [[{'a': '*'}], [{'a': '*'}]]}), print(a)

    def test_n(self):
        a = {'access-token': '123'}
        jmespath.search('"access-token"', a, { 'replacements': ['']})
        assert self.equals(a, {'access-token': ''}), print(a)

    def test_o(self):
        a = {'a': 1}
        jmespath.search('a.b', a, { 'replacements': ['']})
        assert self.equals(a, {'a': 1}), print(a)

    def equals(self, a, b):
        return json.dumps(a) == json.dumps(b)

class TestSearch():
    def test_dashed_key_in_nested_path(self) -> None:
        data = {'headers': {'x-request-id': 'abc'}, 'headers.x-request-id': 'literal'}
        assert jmespath.search('x-request-id', data['headers']) == 'abc'
        assert jmespath.search('headers.x-request-id', data) == 'abc'
        assert jmespath.search('headers.missing-key', data) is None
        assert jmespath.search('"headers.x-request-id"', data) == 'literal'

    def test_falls_back_to_literal_key(self) -> None:
        assert jmespath.search('user.api-key', {'user.api-key': 'abc'}) == 'abc'
        assert jmespath.search('user-data[token]', {'user-data[token]': 'abc'}) == 'abc'
        assert jmespath.search('user-data[token]', {'id': 1}) is None

    def test_dashed_keys_in_compiled_projection(self) -> None:
        data = {'api-calls': [{'x-id': 1}, {'x-id': 2}]}
        query = jmespath.compile('api-calls[*].x-id')
        assert query.search(data) == [1, 2]

    def test_dashed_key_with_numeric_suffix_and_negative_index(self) -> None:
        data = {'items': [{'part-2': 'a'}, {'part-2': 'b'}]}
        assert jmespath.search('items[-1].part-2', data) == 'b'

    def test_preserves_quoted_keys_and_filter_literals(self) -> None:
        data = [{'item-type': 'a-b', 'x-id': 1}, {'item-type': 'c', 'x-id': 2}]
        assert jmespath.search("""[?"item-type" == 'a-b'].x-id""", data) == [1]

    def test_a(self):
        a = [{'foo': [1, [2], [3]]}, {'foo': [1, [2], [3]]}]
        res = jmespath.search('[*].foo[*][*]', a)
        assert self.equals(res, [[[2], [3]], [[2], [3]]]), print(a)

    def equals(self, a, b):
        return json.dumps(a) == json.dumps(b)