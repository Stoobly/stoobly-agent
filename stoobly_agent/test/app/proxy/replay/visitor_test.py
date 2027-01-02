import json
import pdb

import pytest

from unittest.mock import patch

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
        'price(usd-cents)',
        'length(x-y)',
        'a-b[0:2]',
        'cards[]',
        'user[token]',
        'items[*.token',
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

    @pytest.mark.parametrize('name', [
        'price(usd-cents)', 'user-data[token]', 'items[*.token',
    ])
    def test_replace_warns_when_nothing_can_match(self, name: str) -> None:
        data = {'items': [{'token': 'secret'}]}
        with patch.object(jmespath.Logger, 'instance') as instance:
            jmespath.search(name, data, {'replacements': ['*']})
        assert data == {'items': [{'token': 'secret'}]}
        warning = instance.return_value.warning
        warning.assert_called_once()
        assert name in warning.call_args.args[0]

    def test_replace_warns_when_slice_step_is_zero(self) -> None:
        data = {'s': [1, 2, 3]}
        with patch.object(jmespath.Logger, 'instance') as instance:
            jmespath.search('s[::0]', data, {'replacements': ['X']})
        assert data == {'s': [1, 2, 3]}
        warning = instance.return_value.warning
        warning.assert_called_once()
        assert "can't be used for rewriting" in warning.call_args.args[0]
        assert 's[::0]' in warning.call_args.args[0]

    def test_replace_does_not_hide_handler_errors(self) -> None:
        def handle_replace(name, value, i):
            raise TypeError('handler failed')

        with pytest.raises(TypeError, match='handler failed'):
            jmespath.search('user.api-key', {'user': {'api-key': 'a'}}, {
                'handle_replace': handle_replace,
            })

    def test_replace_counts_across_path_and_literal_key(self) -> None:
        data = {'user': {'api-key': 'a'}, 'user.api-key': 'b'}
        replaced = []
        jmespath.search('user.api-key', data, {
            'handle_replace': lambda name, value, i: i,
            'handle_after_replace': lambda name, value, i: replaced.append((value, i)),
        })
        assert replaced == [('a', 0), ('b', 1)]
        assert data == {'user': {'api-key': 0}, 'user.api-key': 1}

    @pytest.mark.parametrize('name, expected', [
        ('cards[*].tokens[*]', [['X', 'X', 'X'], ['X', 'X']]),
        ('cards[*].tokens[0]', [['X', 'a2', 'a3'], ['X', 'b2']]),
        ('cards[*].tokens[-1]', [['a1', 'a2', 'X'], ['b1', 'X']]),
        ('cards[*].tokens[0:2]', [['X', 'X', 'a3'], ['X', 'X']]),
        ('cards[0:2].tokens[*]', [['X', 'X', 'X'], ['X', 'X']]),
    ])
    def test_replace_list_in_every_object(self, name: str, expected: list) -> None:
        data = {'cards': [{'tokens': ['a1', 'a2', 'a3']}, {'tokens': ['b1', 'b2']}]}
        jmespath.search(name, data, {'replacements': ['X']})
        assert data == {'cards': [{'tokens': tokens} for tokens in expected]}

    @pytest.mark.parametrize('name, expected', [
        ('*.tokens[*]', [['X', 'X'], ['X', 'X']]),
        ('*.tokens[0]', [['X', 2], ['X', 4]]),
    ])
    def test_replace_list_in_every_value(self, name: str, expected: list) -> None:
        data = {'a': {'tokens': [1, 2]}, 'b': {'tokens': [3, 4]}}
        jmespath.search(name, data, {'replacements': ['X']})
        assert data == {'a': {'tokens': expected[0]}, 'b': {'tokens': expected[1]}}

    def test_replace_three_nested_lists(self) -> None:
        data = {'a': [{'b': [{'c': [1, 2]}, {'c': [3]}]}, {'b': [{'c': [4, 5]}]}]}
        jmespath.search('a[*].b[*].c[*]', data, {
            'handle_replace': lambda name, value, i: value * 10,
        })
        assert data == {
            'a': [{'b': [{'c': [10, 20]}, {'c': [30]}]}, {'b': [{'c': [40, 50]}]}],
        }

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

    @pytest.mark.parametrize('query', ['foo[', 'user-data[token]'])
    def test_raises_when_reading_an_invalid_path(self, query: str) -> None:
        with pytest.raises(jmespath.jmespath.exceptions.ParseError):
            jmespath.search(query, {'id': 1})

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

class TestSlices():
    def test_query_slices(self) -> None:
        """Return only the items selected by each slice."""
        data = {'cards': ['a', 'b', 'c', 'd']}
        assert jmespath.search('cards[0:2]', data) == ['a', 'b']
        assert jmespath.search('cards[:1]', data) == ['a']
        assert jmespath.search('cards[1:]', data) == ['b', 'c', 'd']
        assert jmespath.search('cards[::2]', data) == ['a', 'c']
        assert jmespath.search('cards[-2:]', data) == ['c', 'd']
        assert data == {'cards': ['a', 'b', 'c', 'd']}

    def test_query_slice_projection(self) -> None:
        """Project a field from the items selected by a slice."""
        data = {'cards': [{'name': 'a'}, {'name': 'b'}, {'name': 'c'}]}
        assert jmespath.search('cards[0:2].name', data) == ['a', 'b']

    def test_rewrite_slices(self) -> None:
        """Rewrite only the list items selected by the slice."""
        cases = [
            ('cards[0:2]', ['a', 'b']),
            ('cards[:1]', ['a']),
            ('cards[1:4:2]', ['b', 'd']),
            ('cards[-2:]', ['c', 'd']),
            ('cards[::-2]', ['d', 'b']),
            ('cards[10:12]', []),
        ]
        original = ['a', 'b', 'c', 'd']
        for query, selected in cases:
            data = {'cards': original.copy()}
            jmespath.search(query, data, {'replacements': ['*']})
            expected = ['*' if item in selected else item for item in original]
            assert data == {'cards': expected}, query

    def test_rewrite_slice_projection(self) -> None:
        """Rewrite only the selected field of the items within the slice."""
        data = {'cards': [
            {'name': 'a', 'id': 1},
            {'name': 'b', 'id': 2},
            {'name': 'c', 'id': 3},
        ]}
        jmespath.search('cards[0:2].name', data, {'replacements': ['x', 'y']})
        assert data == {'cards': [
            {'name': 'x', 'id': 1},
            {'name': 'y', 'id': 2},
            {'name': 'c', 'id': 3},
        ]}

    def test_rewrite_slice_after_index(self) -> None:
        data = {'cards': [['a', 'b', 'c'], ['d', 'e']]}
        jmespath.search('cards[0][0:2]', data, {'replacements': ['*']})
        assert data == {'cards': [['*', '*', 'c'], ['d', 'e']]}

class TestFlattenRewrite():
    def test_rewrite_trailing_flatten_in_every_object(self) -> None:
        data = {'cards': [{'tokens': ['a1', 'a2']}, {'tokens': ['b1', 'b2']}]}
        jmespath.search('cards[*].tokens[]', data, {'replacements': ['X']})
        assert data == {'cards': [{'tokens': ['X', 'X']}, {'tokens': ['X', 'X']}]}

        ordered = {'cards': [{'tokens': ['a1', 'a2']}, {'tokens': ['b1', 'b2']}]}
        jmespath.search('cards[*].tokens[]', ordered, {'replacements': ['1', '2', '3', '4']})
        assert ordered == {'cards': [{'tokens': ['1', '2']}, {'tokens': ['3', '4']}]}

    def test_rewrite_direct_flatten_mixed_items(self) -> None:
        data = {'cards': [['a1', 'a2'], 'b1', ['c1']]}
        jmespath.search('cards[]', data, {'replacements': ['X']})
        assert data == {'cards': [['X', 'X'], 'X', ['X']]}

    def test_rewrite_double_flatten(self) -> None:
        data = {'cards': [[['a1'], 'a2'], 'b1']}
        jmespath.search('cards[][]', data, {'replacements': ['X']})
        assert data == {'cards': [[['X'], 'X'], 'X']}

    def test_rewrite_indexed_flatten(self) -> None:
        data = {'cards': [{'tokens': ['a1', 'a2']}, {'tokens': ['b1', 'b2']}]}
        jmespath.search('cards[0].tokens[]', data, {'replacements': ['X']})
        assert data == {'cards': [{'tokens': ['X', 'X']}, {'tokens': ['b1', 'b2']}]}

    def test_rewrite_slice_then_flatten(self) -> None:
        data = {'cards': [['a1', 'a2'], 'b1', ['c1', 'c2']]}
        jmespath.search('cards[0:2][]', data, {'replacements': ['X']})
        assert data == {'cards': [['X', 'X'], 'X', ['c1', 'c2']]}

    def test_rewrite_flatten_skips_empty_lists(self) -> None:
        data = {'cards': [{'tokens': []}, {'tokens': ['b1']}]}
        jmespath.search('cards[*].tokens[]', data, {'replacements': ['X']})
        assert data == {'cards': [{'tokens': []}, {'tokens': ['X']}]}


class TestFilterProjections():
    def test_rewrite_filter_projection_list_items(self) -> None:
        data = {'cards': [
            {'on': 1, 'tokens': ['a1', 'a2']},
            {'on': 1, 'tokens': ['b1', 'b2']},
        ]}
        jmespath.search('cards[?on].tokens[*]', data, {'replacements': ['X']})
        assert data == {'cards': [
            {'on': 1, 'tokens': ['X', 'X']},
            {'on': 1, 'tokens': ['X', 'X']},
        ]}

    @pytest.mark.parametrize('query', [
        'cards[?on].tokens[*]',
        'cards[?on == `1`].tokens[*]',
    ])
    def test_rewrite_filter_projection_skips_unmatched(self, query: str) -> None:
        data = {'cards': [
            {'on': 1, 'tokens': ['a1', 'a2']},
            {'on': False, 'tokens': ['b1', 'b2']},
            {'on': 1, 'tokens': ['c1']},
        ]}
        jmespath.search(query, data, {'replacements': ['X']})
        assert data == {'cards': [
            {'on': 1, 'tokens': ['X', 'X']},
            {'on': False, 'tokens': ['b1', 'b2']},
            {'on': 1, 'tokens': ['X']},
        ]}

    def test_rewrite_filter_projection_does_not_rewrite_nested_predicate(self) -> None:
        data = {'cards': [
            {'id': 'a', 'meta': {'flag': True}},
            {'id': 'b', 'meta': {'flag': False}},
            {'id': 'c', 'meta': {'flag': True}},
        ]}
        jmespath.search('cards[?meta.flag == `true`].id', data, {'replacements': ['X']})
        assert data == {'cards': [
            {'id': 'X', 'meta': {'flag': True}},
            {'id': 'b', 'meta': {'flag': False}},
            {'id': 'X', 'meta': {'flag': True}},
        ]}

    def test_rewrite_filter_projection_field_and_nested_field(self) -> None:
        direct = {'cards': [{'on': 1, 'tokens': 'a'}, {'on': 1, 'tokens': 'b'}]}
        jmespath.search('cards[?on].tokens', direct, {'replacements': ['X']})
        assert direct == {'cards': [{'on': 1, 'tokens': 'X'}, {'on': 1, 'tokens': 'X'}]}

        nested = {'cards': [
            {'on': 1, 'nested': {'token': 'a'}},
            {'on': None, 'nested': {'token': 'b'}},
            {'on': 1, 'nested': {'token': 'c'}},
        ]}
        jmespath.search('cards[?on].nested.token', nested, {'replacements': ['X']})
        assert nested == {'cards': [
            {'on': 1, 'nested': {'token': 'X'}},
            {'on': None, 'nested': {'token': 'b'}},
            {'on': 1, 'nested': {'token': 'X'}},
        ]}

    def test_rewrite_filter_projection_identity(self) -> None:
        data = {'cards': [
            {'on': 1, 'v': 'a'},
            {'on': False, 'v': 'b'},
            {'on': 1, 'v': 'c'},
        ]}
        jmespath.search('cards[?on]', data, {'replacements': ['X']})
        assert data == {'cards': [
            'X',
            {'on': False, 'v': 'b'},
            'X',
        ]}

    def test_rewrite_nested_filter_projection_field(self) -> None:
        data = {'cards': [
            {'on': True, 'nested': {'flag': True, 'id': 'a'}},
            {'on': True, 'nested': {'flag': False, 'id': 'b'}},
            {'on': False, 'nested': {'flag': True, 'id': 'c'}},
        ]}
        jmespath.search('cards[?on].nested[?flag].id', data, {'replacements': ['X']})
        assert data == {'cards': [
            {'on': True, 'nested': {'flag': True, 'id': 'X'}},
            {'on': True, 'nested': {'flag': False, 'id': 'b'}},
            {'on': False, 'nested': {'flag': True, 'id': 'c'}},
        ]}

    def test_rewrite_nested_filter_projection_identity(self) -> None:
        data = {'cards': [
            {'on': True, 'nested': {'flag': True, 'id': 'a'}},
            {'on': True, 'nested': {'flag': False, 'id': 'b'}},
            {'on': False, 'nested': {'flag': True, 'id': 'c'}},
        ]}
        jmespath.search('cards[?on].nested[?flag]', data, {'replacements': ['X']})
        assert data == {'cards': [
            {'on': True, 'nested': 'X'},
            {'on': True, 'nested': {'flag': False, 'id': 'b'}},
            {'on': False, 'nested': {'flag': True, 'id': 'c'}},
        ]}

    def test_rewrite_chained_subexpression_nested_identity_filter(self) -> None:
        data = {'cards': [
            {'on': True, 'a': {'b': {'flag': True, 'id': 'x'}}},
            {'on': True, 'a': {'b': {'flag': False, 'id': 'y'}}},
            {'on': False, 'a': {'b': {'flag': True, 'id': 'z'}}},
        ]}
        jmespath.search('cards[?on].a.b[?flag]', data, {'replacements': ['X']})
        assert data == {'cards': [
            {'on': True, 'a': {'b': 'X'}},
            {'on': True, 'a': {'b': {'flag': False, 'id': 'y'}}},
            {'on': False, 'a': {'b': {'flag': True, 'id': 'z'}}},
        ]}

    def test_rewrite_filter_projection_then_flatten(self) -> None:
        data = {'cards': [
            {'on': True, 'v': 'a'},
            {'on': False, 'v': 'b'},
            {'on': True, 'v': 'c'},
        ]}
        jmespath.search('cards[?on][]', data, {'replacements': ['X']})
        assert data == {'cards': [
            'X',
            {'on': False, 'v': 'b'},
            'X',
        ]}

    def test_rewrite_filter_projection_then_wildcard(self) -> None:
        data = {'cards': [['a', 'b'], [], ['c']]}
        jmespath.search('cards[?@][*]', data, {'replacements': ['X']})
        assert data == {'cards': [['X', 'X'], [], ['X']]}

    def test_rewrite_filter_projection_multiselect_hash_leaves_source_unchanged(self) -> None:
        data = {'cards': [
            {'on': True, 'a': 1, 'b': 'keep-1'},
            {'on': False, 'a': 2, 'b': 'keep-2'},
            {'on': True, 'a': 0, 'b': 'keep-3'},
        ]}
        jmespath.search('cards[?on].{x: a, y: b}[?x]', data, {'replacements': ['X']})
        assert data == {'cards': [
            {'on': True, 'a': 1, 'b': 'keep-1'},
            {'on': False, 'a': 2, 'b': 'keep-2'},
            {'on': True, 'a': 0, 'b': 'keep-3'},
        ]}
