import unittest

from evidence_core import make_document, paragraphs
from field_hints import MAX_FIELDS, extract_field_hints


def hint_for(content, title='字段材料.json', document_id='hint-doc'):
    doc = make_document(content, title, 'v1', 'evidence', document_id=document_id)
    paragraph = paragraphs(doc)[0]
    hint = extract_field_hints(paragraph)
    for field in hint['fields']:
        start = field['start'] - paragraph['start']
        end = field['end'] - paragraph['start']
        assert paragraph['text'][start:end] == field['line']
    return hint


class FieldHintTests(unittest.TestCase):
    def test_val_and_test_accuracy_keep_original_keys(self):
        hint = hint_for('val_best.v_accuracy = 0.842\ntest.test_accuracy = 0.856')
        self.assertEqual([f['key'] for f in hint['fields']],
                         ['val_best.v_accuracy', 'test.test_accuracy'])
        self.assertEqual([f['value'] for f in hint['fields']], ['0.842', '0.856'])
        self.assertFalse(hint['truncated'])

    def test_subset_sample_and_finetune_keys_are_not_merged(self):
        hint = hint_for('subset_size = 200\n'
                        'accuracy.bert_pretrained = 0.54\n'
                        'accuracy.bert_finetuned = 0.91')
        self.assertEqual([f['key'] for f in hint['fields']],
                         ['subset_size', 'accuracy.bert_pretrained', 'accuracy.bert_finetuned'])
        self.assertEqual(hint['fields'][0]['kind'], 'sample_count')
        self.assertTrue(all(f['record'] is None for f in hint['fields']))

    def test_two_records_with_same_sample_count_stay_separate(self):
        hint = hint_for('[0].dataset = "subset-north"\n'
                        '[0].subset_size = 200\n'
                        '[0].accuracy.model_c = 0.91\n'
                        '[1].dataset = "subset-south"\n'
                        '[1].subset_size = 200\n'
                        '[1].accuracy.model_d = 0.885')
        self.assertEqual([f['record'] for f in hint['fields']], ['0', '0', '1', '1'])
        self.assertEqual([f['label'] for f in hint['fields']],
                         ['subset-north', 'subset-north', 'subset-south', 'subset-south'])
        samples = [f for f in hint['fields'] if f['kind'] == 'sample_count']
        self.assertEqual(len(samples), 2)
        self.assertEqual([f['key'] for f in samples], ['[0].subset_size', '[1].subset_size'])
        self.assertFalse(any('subset-north' in f['key'] and 'subset-south' in f['key']
                             for f in hint['fields']))

    def test_bare_accuracy_without_scope_is_omitted(self):
        self.assertEqual(hint_for('accuracy.model_c = 0.91')['fields'], [])

    def test_accuracy_requires_its_own_record_sample(self):
        hint = hint_for('[0].subset_size = 200\n'
                        '[0].accuracy.model_c = 0.91\n'
                        '[1].accuracy.model_d = 0.885')
        self.assertEqual([f['key'] for f in hint['fields']],
                         ['[0].subset_size', '[0].accuracy.model_c'])

    def test_non_numeric_and_unrelated_fields_are_ignored(self):
        hint = hint_for('model = "qwen2.5:7b"\nnote = 没有准确率\n[0].tok_per_sec = 10')
        self.assertEqual(hint['fields'], [])

    def test_field_cap_reports_omitted(self):
        rows = ['subset_size = 200'] + [f'accuracy.model_{index} = 0.{index:02d}' for index in range(12)]
        hint = hint_for('\n'.join(rows))
        self.assertEqual(len(hint['fields']), MAX_FIELDS)
        self.assertTrue(hint['truncated'])
        self.assertEqual(hint['omitted'], len(rows) - MAX_FIELDS)

    def test_empty_paragraph_returns_empty_entry(self):
        hint = extract_field_hints({'id': 'p-empty', 'document_id': 'd', 'version': 'v1',
                                    'text': '', 'start': 0, 'end': 0})
        self.assertEqual(hint['fields'], [])
        self.assertFalse(hint['truncated'])
        self.assertEqual(hint['candidate_id'], 'p-empty')
        self.assertEqual(hint['document_id'], 'd')
        self.assertEqual(hint['version'], 'v1')

    def test_scope_labels_only_when_field_states_its_scope(self):
        hint = hint_for('val_best.v_accuracy = 0.842\n'
                        'test.test_accuracy = 0.856\n'
                        '[0].dataset = "subset-east"\n'
                        '[0].subset_size = 200\n'
                        '[0].accuracy.model_c = 0.91\n'
                        'accuracy.unscoped = 0.77')
        by_key = {f['key']: f for f in hint['fields']}
        self.assertEqual(by_key['val_best.v_accuracy']['scope_text'], '验证集准确率')
        self.assertEqual(by_key['test.test_accuracy']['scope_text'], '测试集准确率')
        self.assertEqual(by_key['[0].subset_size']['scope_text'], '子集样本数')
        self.assertEqual(by_key['[0].accuracy.model_c']['scope_text'], '范围待核对')
        self.assertEqual(by_key['[0].accuracy.model_c']['scope_status'], 'unknown')
        self.assertEqual(by_key['[0].subset_size']['group'], '[0] · subset-east')
        self.assertNotIn('accuracy.unscoped', by_key)

    def test_conflicting_scope_and_model_suffix_remain_unknown(self):
        hint = hint_for('subset_size = 200\nvalidation.test_accuracy = 0.73\n'
                        'accuracy.test_model = 0.81\ntest.test_accuracy = 0.93')
        fields = {field['key']: field for field in hint['fields']}
        for key in ('validation.test_accuracy', 'accuracy.test_model'):
            self.assertEqual(fields[key]['scope_status'], 'unknown')
            self.assertEqual(fields[key]['scope_text'], '范围待核对')
        self.assertEqual(fields['test.test_accuracy']['scope_text'], '测试集准确率')

    def test_original_value_and_field_id_are_preserved(self):
        hint = hint_for('subset_size = 200\ntest.test_accuracy = 0.8560%')
        fields = hint['fields']
        self.assertEqual([f['value'] for f in fields], ['200', '0.8560%'])
        self.assertEqual([f['line'] for f in fields],
                         ['subset_size = 200', 'test.test_accuracy = 0.8560%'])
        for field in fields:
            self.assertTrue(field['field_id'].startswith(hint['candidate_id'] + ':'))
            self.assertEqual(field['group'], '本段')

    def test_non_bmp_prefix_keeps_codepoint_spans(self):
        hint = hint_for('🧪 非BMP前缀\n[0].subset_size = 200\n'
                        '[0].accuracy.model_c = 0.910\n'
                        '[0].accuracy.model_c = 0.910')
        duplicates = [f for f in hint['fields'] if f['line'] == '[0].accuracy.model_c = 0.910']
        self.assertEqual(len(duplicates), 2)
        self.assertNotEqual(duplicates[0]['start'], duplicates[1]['start'])
        self.assertNotEqual(duplicates[0]['field_id'], duplicates[1]['field_id'])

    def test_comparison_field_descriptor_uses_candidate_metadata(self):
        from field_hints import comparison_field
        doc = make_document('test.test_accuracy = 0.856', '结果.json', 'v7', 'evidence', document_id='d7')
        candidate = paragraphs(doc)[0]
        field = extract_field_hints(candidate)['fields'][0]
        descriptor = comparison_field(candidate, field)
        self.assertEqual(descriptor['title'], '结果.json')
        self.assertEqual(descriptor['version'], 'v7')
        self.assertEqual(descriptor['document_id'], 'd7')
        self.assertEqual(descriptor['line'], 'test.test_accuracy = 0.856')
        self.assertEqual(descriptor['scope_text'], '测试集准确率')
        self.assertEqual(descriptor['candidate_id'], candidate['id'])


if __name__ == '__main__':
    unittest.main()
