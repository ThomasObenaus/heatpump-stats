import React, { useEffect, useState } from "react";
import axios from "axios";
import Layout from "../components/Layout";
import type { Tariff } from "../types";
import { formatPrice, todayIso, toTariffPeriods } from "../utils/tariffs";

interface EditingState {
  validFrom: string;
  price: string;
}

const apiErrorMessage = (err: unknown, conflictMessage: string): string => {
  if (axios.isAxiosError(err)) {
    switch (err.response?.status) {
      case 409:
        return conflictMessage;
      case 422:
        return "Invalid input: the date must be a valid calendar date and the price greater than 0.";
      case 503:
        return "The database is not available. The price was not saved, please try again later.";
    }
  }
  return "The price could not be saved.";
};

const Settings: React.FC = () => {
  const [tariffs, setTariffs] = useState<Tariff[]>([]);
  const [loading, setLoading] = useState<boolean>(true);
  const [loadError, setLoadError] = useState<string | null>(null);

  const [newValidFrom, setNewValidFrom] = useState<string>("");
  const [newPrice, setNewPrice] = useState<string>("");
  const [addError, setAddError] = useState<string | null>(null);
  const [adding, setAdding] = useState<boolean>(false);

  const [editing, setEditing] = useState<EditingState | null>(null);
  const [editError, setEditError] = useState<string | null>(null);
  const [saving, setSaving] = useState<boolean>(false);

  const fetchTariffs = async () => {
    try {
      const response = await axios.get<Tariff[]>("/api/tariffs");
      setTariffs(response.data);
      setLoadError(null);
    } catch (err) {
      console.error("Failed to fetch tariffs:", err);
      setLoadError("Failed to load electricity prices");
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    fetchTariffs();
  }, []);

  const addTariff = async (e: React.FormEvent) => {
    e.preventDefault();
    const price = Number(newPrice);
    if (!newValidFrom) {
      setAddError("Please enter the date the price is valid from.");
      return;
    }
    if (!newPrice || !(price > 0)) {
      setAddError("The price must be greater than 0.");
      return;
    }

    setAdding(true);
    try {
      await axios.post<Tariff>("/api/tariffs", { valid_from: newValidFrom, price_ct_per_kwh: price });
      setNewValidFrom("");
      setNewPrice("");
      setAddError(null);
      await fetchTariffs();
    } catch (err) {
      console.error("Failed to add tariff:", err);
      setAddError(apiErrorMessage(err, "A price already exists for this date. Correct it in the table below using the edit button."));
    } finally {
      setAdding(false);
    }
  };

  const startEditing = (tariff: Tariff) => {
    setEditing({ validFrom: tariff.valid_from, price: String(tariff.price_ct_per_kwh) });
    setEditError(null);
  };

  const cancelEditing = () => {
    setEditing(null);
    setEditError(null);
  };

  const savePrice = async () => {
    if (!editing) return;
    const price = Number(editing.price);
    if (!editing.price || !(price > 0)) {
      setEditError("The price must be greater than 0.");
      return;
    }

    setSaving(true);
    try {
      const response = await axios.put<Tariff>(`/api/tariffs/${editing.validFrom}`, { price_ct_per_kwh: price });
      setTariffs((prev) => prev.map((t) => (t.valid_from === response.data.valid_from ? response.data : t)));
      setEditing(null);
      setEditError(null);
    } catch (err) {
      console.error("Failed to update tariff:", err);
      setEditError(apiErrorMessage(err, "This price no longer exists."));
    } finally {
      setSaving(false);
    }
  };

  const handleEditKeyDown = (e: React.KeyboardEvent) => {
    if (e.key === "Enter") {
      e.preventDefault();
      savePrice();
    } else if (e.key === "Escape") {
      cancelEditing();
    }
  };

  const periods = toTariffPeriods(tariffs);
  const today = todayIso();

  return (
    <Layout>
      <div className="w-full max-w-4xl">
        <h1 className="text-2xl font-bold text-gray-900 mb-6">Settings</h1>

        <section className="bg-white shadow rounded-lg p-6 mb-6" aria-labelledby="add-price-heading">
          <h2 id="add-price-heading" className="text-lg font-semibold text-gray-900 mb-4">
            Add new price
          </h2>
          <form onSubmit={addTariff} noValidate className="flex flex-wrap items-end gap-4">
            <div>
              <label htmlFor="new-valid-from" className="block text-sm font-medium text-gray-700 mb-1">
                Valid from
              </label>
              <input
                id="new-valid-from"
                type="date"
                value={newValidFrom}
                onChange={(e) => setNewValidFrom(e.target.value)}
                className="border border-gray-300 rounded px-2 py-1 text-sm focus:outline-none focus:ring-2 focus:ring-blue-500"
              />
            </div>
            <div>
              <label htmlFor="new-price" className="block text-sm font-medium text-gray-700 mb-1">
                Price
              </label>
              <div className="flex items-center">
                <input
                  id="new-price"
                  type="number"
                  step="0.01"
                  min="0.01"
                  inputMode="decimal"
                  value={newPrice}
                  onChange={(e) => setNewPrice(e.target.value)}
                  className="w-28 border border-gray-300 rounded px-2 py-1 text-sm text-right focus:outline-none focus:ring-2 focus:ring-blue-500"
                />
                <span className="ml-2 text-sm text-gray-500">ct/kWh</span>
              </div>
            </div>
            <button
              type="submit"
              disabled={adding}
              className="px-4 py-2 text-sm font-medium rounded-md text-white bg-blue-600 hover:bg-blue-700 disabled:opacity-50 focus:outline-none focus:ring-2 focus:ring-offset-2 focus:ring-blue-500"
            >
              Add price
            </button>
          </form>
          {addError && (
            <p className="mt-3 text-sm text-red-600" role="alert">
              {addError}
            </p>
          )}
        </section>

        <section className="bg-white shadow rounded-lg p-6" aria-labelledby="prices-heading">
          <h2 id="prices-heading" className="text-lg font-semibold text-gray-900 mb-4">
            Electricity prices
          </h2>

          {loading ? (
            <div className="flex justify-center py-12">
              <div className="animate-spin rounded-full h-12 w-12 border-b-2 border-blue-600"></div>
            </div>
          ) : loadError ? (
            <div className="bg-red-100 border border-red-400 text-red-700 px-4 py-3 rounded relative" role="alert">
              <strong className="font-bold">Error: </strong>
              <span className="block sm:inline">{loadError}</span>
            </div>
          ) : periods.length === 0 ? (
            <p className="text-sm text-gray-500">No prices yet. Energy costs cannot be calculated until a price is added.</p>
          ) : (
            <div className="overflow-x-auto">
              <table className="min-w-full text-sm">
                <thead>
                  <tr className="border-b border-gray-200 text-left text-xs uppercase text-gray-500">
                    <th scope="col" className="px-3 py-2 font-medium">
                      Valid from
                    </th>
                    <th scope="col" className="px-3 py-2 font-medium">
                      Valid until
                    </th>
                    <th scope="col" className="px-3 py-2 font-medium text-right">
                      Price (ct/kWh)
                    </th>
                    <th scope="col" className="px-3 py-2">
                      <span className="sr-only">Actions</span>
                    </th>
                  </tr>
                </thead>
                <tbody>
                  {periods.map((period) => {
                    const isEditing = editing?.validFrom === period.valid_from;
                    return (
                      <React.Fragment key={period.valid_from}>
                        <tr className={`border-b border-gray-100 ${isEditing ? "bg-blue-50" : "group hover:bg-gray-50"}`}>
                          <td className="px-3 py-2 text-gray-900">
                            {period.valid_from}
                            {period.isCurrent && (
                              <span className="ml-2 rounded-full bg-blue-100 px-2 py-0.5 text-xs font-semibold text-blue-700">current</span>
                            )}
                          </td>
                          <td className="px-3 py-2 text-gray-500">{period.valid_until ?? "open"}</td>
                          <td className="px-3 py-2 text-right tabular-nums text-gray-900">
                            {isEditing ? (
                              <input
                                type="number"
                                step="0.01"
                                min="0.01"
                                inputMode="decimal"
                                aria-label={`Price from ${period.valid_from} in ct/kWh`}
                                value={editing.price}
                                onChange={(e) => setEditing({ ...editing, price: e.target.value })}
                                onKeyDown={handleEditKeyDown}
                                autoFocus
                                disabled={saving}
                                className="w-28 border border-blue-300 rounded px-2 py-1 text-right focus:outline-none focus:ring-2 focus:ring-blue-500"
                              />
                            ) : (
                              formatPrice(period.price_ct_per_kwh)
                            )}
                          </td>
                          <td className="px-3 py-2 text-right whitespace-nowrap">
                            {isEditing ? (
                              <>
                                <button
                                  onClick={savePrice}
                                  disabled={saving}
                                  className="text-green-600 hover:text-green-800 p-1"
                                  aria-label="Save price"
                                  title="Save (Enter)"
                                >
                                  <svg className="h-5 w-5" fill="none" viewBox="0 0 24 24" stroke="currentColor" aria-hidden="true">
                                    <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M5 13l4 4L19 7" />
                                  </svg>
                                </button>
                                <button
                                  onClick={cancelEditing}
                                  disabled={saving}
                                  className="text-gray-500 hover:text-gray-700 p-1"
                                  aria-label="Cancel editing"
                                  title="Cancel (Escape)"
                                >
                                  <svg className="h-5 w-5" fill="none" viewBox="0 0 24 24" stroke="currentColor" aria-hidden="true">
                                    <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M6 18L18 6M6 6l12 12" />
                                  </svg>
                                </button>
                              </>
                            ) : (
                              <button
                                onClick={() => startEditing(period)}
                                className="text-gray-400 hover:text-blue-600 p-1"
                                aria-label={`Edit price from ${period.valid_from}`}
                                title="Edit price"
                              >
                                <svg className="h-4 w-4" fill="none" viewBox="0 0 24 24" stroke="currentColor" aria-hidden="true">
                                  <path
                                    strokeLinecap="round"
                                    strokeLinejoin="round"
                                    strokeWidth={2}
                                    d="M15.232 5.232l3.536 3.536m-2.036-5.036a2.5 2.5 0 113.536 3.536L6.5 21.036H3v-3.572L16.732 3.732z"
                                  />
                                </svg>
                              </button>
                            )}
                          </td>
                        </tr>
                        {isEditing && (period.valid_from <= today || editError) && (
                          <tr className="bg-blue-50">
                            <td colSpan={4} className="px-3 pb-3">
                              {period.valid_from <= today && (
                                <p className="rounded bg-amber-100 px-3 py-2 text-xs text-amber-800">
                                  Changing this price also recalculates past costs from {period.valid_from}
                                  {period.valid_until ? ` to ${period.valid_until}` : " until today"}.
                                </p>
                              )}
                              {editError && (
                                <p className="mt-2 text-sm text-red-600" role="alert">
                                  {editError}
                                </p>
                              )}
                            </td>
                          </tr>
                        )}
                      </React.Fragment>
                    );
                  })}
                </tbody>
              </table>
            </div>
          )}
        </section>
      </div>
    </Layout>
  );
};

export default Settings;
