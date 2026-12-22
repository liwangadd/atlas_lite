import { del, get, post, put } from "./requestFactory";
import { AccessMeRead, IpBindingCreate, IpBindingRead, IpBindingUpdate } from "./types";

export function fetchAccessMe(): Promise<AccessMeRead> {
  return get<AccessMeRead>("/access/me");
}

export function fetchIpBindings(): Promise<IpBindingRead[]> {
  return get<IpBindingRead[]>("/access/bindings");
}

export function createIpBinding(payload: IpBindingCreate): Promise<IpBindingRead> {
  return post<IpBindingRead>("/access/bindings", payload);
}

export function updateIpBinding(
  bindingId: number,
  payload: IpBindingUpdate,
): Promise<IpBindingRead> {
  return put<IpBindingRead>(`/access/bindings/${bindingId}`, payload);
}

export function deleteIpBinding(bindingId: number): Promise<void> {
  return del(`/access/bindings/${bindingId}`);
}
