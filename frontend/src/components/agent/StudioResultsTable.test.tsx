import '@testing-library/jest-dom/vitest';
import { fireEvent, render, screen, within } from '@testing-library/react';
import { describe, expect, it } from 'vitest';
import { StudioResultsTable, csvCell } from './StudioResultsTable';

describe('result interaction and export safety',()=>{
  it('sorts numeric values, searches all columns, and recovers from no results',()=>{
    render(<StudioResultsTable title="Test records" rows={[{name:'Alpha',count:10},{name:'Beta',count:2}]} columns={[{key:'name',label:'Name',value:r=>r.name},{key:'count',label:'Count',value:r=>r.count}]} filename="test"/>);
    fireEvent.click(screen.getByRole('button',{name:'Count'}));
    const rows=screen.getAllByRole('row');
    expect(within(rows[1]).getByText('Beta')).toBeInTheDocument();
    expect(screen.getByRole('columnheader',{name:'Count'})).toHaveAttribute('aria-sort','ascending');
    fireEvent.change(screen.getByRole('textbox'),{target:{value:'missing'}});
    expect(screen.getByText(/No matching records/)).toBeInTheDocument();
    expect(screen.getByRole('button',{name:'Export CSV'})).toBeDisabled();
    fireEvent.click(screen.getByRole('button',{name:'Clear search'}));
    expect(screen.getByText('Beta')).toBeInTheDocument();
  });
  it('escapes commas, quotes, newlines and spreadsheet formulas',()=>{
    expect(csvCell('A,"B"\nC')).toBe('"A,""B""\nC"');
    expect(csvCell('=HYPERLINK("x")')).toBe('"\'=HYPERLINK(""x"")"');
    expect(csvCell(12)).toBe('"12"');
  });
});
