import { renderToStaticMarkup } from 'react-dom/server';
import { expect, test } from 'vitest';

import { StatusLine } from './StatusLine';

test('shows the service and its status', () => {
  expect(renderToStaticMarkup(<StatusLine service="API" status="ok" />)).toContain('API: ok');
});
