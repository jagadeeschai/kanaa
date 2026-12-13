import { expect, it, vi } from 'vitest';
import { render, screen, fireEvent, waitFor } from '@testing-library/react';
import Everyday from '../../src/components/Everyday';
import { templates } from '../../src/timeline/everyday';
import * as client from '../../src/api/client';

it('reuses the saved offer and submits an independent editable project', async () => {
  const saved = {template:'shop',fields:['Bakery','Cake','₹100','Friday','Call us'],media:[1],logo:2,look:'Minimal white',tamil:true};
  localStorage.setItem('kanaa.everyday.v2.shop', JSON.stringify(saved));
  vi.spyOn(client,'getPhoto').mockImplementation(async id=>({id,media_type:'image',width:1080,height:1920} as any));
  const create = vi.spyOn(client,'requestJson').mockResolvedValue({id:123});
  const created=vi.fn();
  render(<Everyday media={[]} created={created}/>);
  fireEvent.click(screen.getByText('Quick videos'));
  for(const spec of templates) expect(screen.getByText(spec.name)).toBeTruthy();
  fireEvent.click(screen.getByText('Shop offer'));
  fireEvent.click(screen.getByText('Make another like this'));
  fireEvent.change(screen.getByDisplayValue('₹100'),{target:{value:'₹120'}});
  fireEvent.click(screen.getByText('Create and review'));
  await waitFor(()=>expect(created).toHaveBeenCalledWith({id:123}));
  expect(create.mock.calls[0][0]).toBe('/api/projects');
  const body=JSON.parse(String(create.mock.calls[0][1]?.body));
  expect(body.media_ids).toEqual([1,2]);
  expect(body.template_timeline.layers.find((l:any)=>l.name==='Headlines').items[1].text).toBe('₹120');
});
